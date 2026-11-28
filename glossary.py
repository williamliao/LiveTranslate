"""V1.4: immutable glossary snapshots, Japanese normalization and safe reload."""
import json
import logging
from pathlib import Path
import re
import threading
import time
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

log = logging.getLogger('LiveTranslate.Glossary')
HONORIFICS = ('ちゃん', 'さん', '先輩')
KANA_RUN = re.compile(r'[ぁ-ゖーゝゞ]+')

def norm(value):
    return unicodedata.normalize('NFKC', value).casefold()

def kana_norm(value):
    return ''.join(chr(ord(c)-0x60) if 0x30A1 <= ord(c) <= 0x30F6 or c in 'ヽヾ' else c for c in norm(value))

def ascii_word(c):
    return c.isascii() and (c.isalnum() or c == '_')

@dataclass(frozen=True)
class Snapshot:
    terms: tuple = ()
    keys: tuple = ()
    fuzzy: tuple = ()

class Glossary:
    def __init__(self, config=None, base_dir=None):
        config = config or {}
        self.enabled = bool(config.get('enabled', False))
        self.asr_enabled = bool(config.get('asr', {}).get('enabled', True))
        tl = config.get('translation', {})
        self.tl_enabled = bool(tl.get('enabled', True))
        self.max_hotwords = max(0, int(config.get('asr', {}).get('max_hotwords', 50)))
        self.max_matches = max(0, int(tl.get('max_matches', 10)))
        self.source_language = 'ja'
        self.target_languages = tuple(config.get('target_languages', ['zh', 'zh-TW']))
        self.kana_equivalence = bool(tl.get('kana_equivalence', True))
        self.expand_honorifics = bool(tl.get('expand_honorifics', True))
        self.fuzzy_kana = bool(tl.get('fuzzy_kana', False))
        self.auto_reload = bool(tl.get('auto_reload', True))
        self._lock = threading.RLock()
        self._snapshot = Snapshot()
        self._signature = None
        self._next_check = 0.0
        self._last_error = None
        directory = (Path(base_dir or Path(__file__).parent) / config.get('directory', 'glossary')).resolve()
        active = config.get('active', [])
        if isinstance(active, str):
            active = [active]
        self._paths = tuple(directory / name for name in active)
        self._directory = directory
        if self.enabled:
            self._reload(force=True)

    @property
    def terms(self):
        return self._snapshot.terms

    def _key(self, value):
        return kana_norm(value) if self.kana_equivalence else norm(value)

    def _file_signature(self):
        signatures = []
        for path in self._paths:
            if path.resolve().parent != self._directory or path.suffix.lower() != '.json':
                raise ValueError('Expected a JSON filename inside glossary directory')
            st = path.stat()
            signatures.append((st.st_mtime_ns, st.st_size, st.st_ino))
        return tuple(signatures)

    def _load(self):
        rows = []
        for path in self._paths:
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(data['terms'], list):
                raise ValueError(f'{path.name}: terms must be a list')
            for entry in data['terms']:
                source, target = entry['source'], entry['target']
                aliases = entry.get('aliases', [])
                if not isinstance(aliases, list) or not all(isinstance(x, str) for x in [source, target, *aliases]):
                    raise ValueError(f'{path.name}: invalid term or aliases')
                if not source.strip() or not target.strip():
                    continue
                for flag in ('honorifics', 'fuzzy'):
                    if flag in entry and not isinstance(entry[flag], bool):
                        raise ValueError(f'{path.name}: {flag} must be boolean')
                rows.append((source.strip(), target.strip(), tuple(x.strip() for x in aliases if x.strip()), entry.get('honorifics', True), entry.get('fuzzy', False)))
        # Merge exact canonical duplicates with the same target; retain conflicting
        # targets so that ambiguous keys can be rejected instead of silently overwritten.
        merged = {}
        for source, target, aliases, honorifics, fuzzy in rows:
            k = (norm(source), target)
            if k in merged:
                s, t, a, h, f = merged[k]
                merged[k] = (s, t, tuple(dict.fromkeys((*a, *aliases))), h and honorifics, f or fuzzy)
            else:
                merged[k] = (source, target, aliases, honorifics, fuzzy)
        rows = tuple(merged.values())
        terms = tuple(row[:3] for row in rows)
        explicit, generated = defaultdict(list), defaultdict(list)
        for i, (source, target, aliases, honorifics, fuzzy) in enumerate(rows):
            for word in (source, *aliases):
                key = self._key(word)
                if not key:
                    continue
                item = (i, word, word == source, fuzzy)
                explicit[key].append(item)
                # Only extend a stem with an already-attested honorific. Never
                # strip the suffix to create a new bare nickname.
                if self.expand_honorifics and honorifics:
                    for suffix in HONORIFICS:
                        if key.endswith(suffix) and len(key) - len(suffix) >= 2:
                            stem = key[:-len(suffix)]
                            for replacement in HONORIFICS:
                                new_key = stem + replacement
                                if new_key != key:
                                    generated[new_key].append((i, new_key, False, False))
                            break
        keys, fuzzy_keys = [], []
        for key in sorted(set(explicit) | set(generated)):
            # Exact declared aliases outrank derived variants; conflicting declared
            # aliases are omitted. Conflicting generated aliases are omitted too.
            pool = explicit.get(key) or generated[key]
            targets = {terms[item[0]][1] for item in pool}
            if len(targets) > 1:
                log.warning('Glossary conflict: %r -> %s; skipped', key, sorted(targets))
                # Keep a blocked span in the matcher so a shorter alias cannot
                # claim the ambiguous name at the same position.
                keys.append((key, -1, key, False))
                continue
            i, word, canonical, _ = min(pool, key=lambda x: (not x[2], x[0]))
            keys.append((key, i, word, canonical))
            if (key in explicit and any(item[3] for item in pool) and len(key) >= 5
                    and KANA_RUN.fullmatch(key)):
                fuzzy_keys.append((key, i, word, canonical))
        return Snapshot(terms, tuple(keys), tuple(fuzzy_keys))

    def _reload(self, force=False):
        if not self.enabled or (not force and not self.auto_reload):
            return
        with self._lock:
            now = time.monotonic()
            if not force and now < self._next_check:
                return
            self._next_check = now + 1.0
            try:
                before = self._file_signature()
                if not force and before == self._signature:
                    return
                snapshot = self._load()
                after = self._file_signature()
                if before != after:
                    raise ValueError('Glossary changed during read; retrying')
                self._snapshot = snapshot
                self._signature = after
                self._last_error = None
                log.info('Glossary loaded: %d terms, %d normalized keys', len(snapshot.terms), len(snapshot.keys))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                message = str(exc)
                if message != self._last_error:
                    log.warning('Glossary reload failed; retaining last valid snapshot: %s', exc)
                    self._last_error = message

    def hotwords(self, language='auto'):
        if not self.enabled or not self.asr_enabled or language not in ('auto', self.source_language):
            return []
        self._reload()
        # Never send generated variants or fuzzy matches to ASR.
        words, seen = [], set()
        for source, _, aliases in self._snapshot.terms:
            for word in (source, *aliases):
                key = norm(word)
                if key not in seen:
                    seen.add(key)
                    words.append(word)
        words = words[:self.max_hotwords]
        log.info('ASR hotwords selected: %d', len(words))
        log.debug('ASR hotwords list: %s', words)
        return words

    def match(self, text):
        if not self.enabled or not self.max_matches:
            return []
        self._reload()
        snapshot = self._snapshot
        surface = norm(text)
        text = self._key(text)
        candidates = []
        for key, index, word, canonical in snapshot.keys:
            start = 0
            while True:
                pos = text.find(key, start)
                if pos < 0:
                    break
                end = pos + len(key)
                if not ((ascii_word(key[0]) and pos and ascii_word(text[pos-1])) or
                        (ascii_word(key[-1]) and end < len(text) and ascii_word(text[end]))):
                    hit = word if norm(word) == surface[pos:end] else surface[pos:end]
                    candidates.append((pos, end, index, hit, canonical))
                start = pos + 1
        candidates.sort(key=lambda x: (-(x[1]-x[0]), x[0], x[2] != -1, not x[4], x[2]))
        occupied, groups = [], {}
        def accept(pos, end, index, hit):
            if any(pos < b and a < end for a, b in occupied):
                return
            occupied.append((pos, end))
            if index < 0:
                return
            source, target, _ = snapshot.terms[index]
            if index not in groups:
                groups[index] = (end-pos, source, target, [])
            if hit not in groups[index][3]:
                groups[index][3].append(hit)
        for pos, end, index, hit, _ in candidates:
            accept(pos, end, index, hit)
        # Optional conservative fuzzy matching: entire kana run, one substitution,
        # >=5 characters, explicitly opted-in entries, unique target, no overlap.
        if self.fuzzy_kana and self.kana_equivalence:
            for run in KANA_RUN.finditer(text):
                pos, end = run.span()
                value = run.group()
                if len(value) < 5 or any(pos < b and a < end for a, b in occupied):
                    continue
                possible = [(i, word) for key, i, word, _ in snapshot.fuzzy
                            if len(key) == len(value) and sum(a != b for a,b in zip(key,value)) == 1]
                if possible and len({snapshot.terms[i][1] for i,_ in possible}) == 1:
                    i, word = possible[0]
                    accept(pos, end, i, surface[pos:end])
                    log.debug('Glossary fuzzy candidate: %s -> %s', surface[pos:end], snapshot.terms[i][1])
        return list(groups.values())[:self.max_matches]

    def prompt(self, text, source_language, target_language):
        if not self.enabled or not self.tl_enabled or source_language != self.source_language or target_language not in self.target_languages:
            return ''
        matches = self.match(text)
        if not matches:
            return ''
        log.debug('Glossary matched %d terms: %s', len(matches), [f'{hits} -> {target}' for _, source, target, hits in matches])
        lines = ['\n\nUse the following terminology for the current source text when contextually appropriate. These mappings override general instructions to leave names untranslated. Do not add terms absent from the source. Output only the requested translation.']
        lines.extend(json.dumps({'source': s, 'matched': h, 'target': t}, ensure_ascii=False) for _, s, t, h in matches)
        return '\n'.join(lines)
