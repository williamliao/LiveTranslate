"""Read-only glossary snapshot for ASR and translation."""
import json
import logging
from pathlib import Path
import unicodedata

log = logging.getLogger('LiveTranslate.Glossary')

def norm(value):
    return unicodedata.normalize('NFKC', value).casefold()

class Glossary:
    def __init__(self, config=None, base_dir=None):
        config = config or {}
        self.enabled = bool(config.get('enabled', False))
        self.asr_enabled = bool(config.get('asr', {}).get('enabled', True))
        self.tl_enabled = bool(config.get('translation', {}).get('enabled', True))
        self.max_hotwords = max(0, int(config.get('asr', {}).get('max_hotwords', 50)))
        self.max_matches = max(0, int(config.get('translation', {}).get('max_matches', 10)))
        self.source_language = 'ja'
        self.target_languages = tuple(config.get('target_languages', ['zh', 'zh-TW']))
        self.terms = ()
        if not self.enabled:
            return
        directory = Path(base_dir or Path(__file__).parent) / config.get('directory', 'glossary')
        active = config.get('active', [])
        if isinstance(active, str):
            active = [active]
        terms = {}
        for name in active:
            try:
                path = (directory / name).resolve()
                if path.parent != directory.resolve() or path.suffix.lower() != '.json':
                    raise ValueError('Expected a JSON filename inside glossary directory')
                data = json.loads(path.read_text(encoding='utf-8-sig'))
                for entry in data['terms']:
                    source, target = entry['source'], entry['target']
                    aliases = entry.get('aliases', [])
                    if not isinstance(aliases, list) or not all(isinstance(x, str) for x in [source, target, *aliases]):
                        raise ValueError('Invalid term or aliases')
                    if not source.strip() or not target.strip():
                        continue
                    terms[norm(source)] = (source.strip(), target.strip(), tuple(x.strip() for x in aliases if x.strip()))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                log.warning('Glossary file %s: %s', name, exc)
        self.terms = tuple(terms.values())
        log.info('Glossary loaded: %d terms', len(self.terms))

    def hotwords(self, language='auto'):
        if (
            not self.enabled
            or not self.asr_enabled
            or language not in ('auto', self.source_language)
        ):
            return []

        words = []
        seen = set()

        for source, _, aliases in self.terms:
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
        """Longest non-overlapping normalized spans; each term is emitted once."""
        text = norm(text)
        candidates = []
        for index, (source, target, aliases) in enumerate(self.terms):
            seen = set()
            for word in (source, *aliases):
                key = norm(word)
                if not key or key in seen:
                    continue
                seen.add(key)
                start = 0
                while True:
                    pos = text.find(key, start)
                    if pos < 0:
                        break
                    end = pos + len(key)
                    # Latin-only names must not match inside a larger ASCII word.
                    def ascii_word(c):
                        return c.isascii() and (c.isalnum() or c == '_')
                    if not ((ascii_word(key[0]) and pos and ascii_word(text[pos - 1])) or
                            (ascii_word(key[-1]) and end < len(text) and ascii_word(text[end]))):
                        candidates.append((pos, end, index, word, word == source))
                    start = pos + 1
        # Longer match wins. Equal spans prefer canonical names, then file order.
        candidates.sort(key=lambda x: (-(x[1]-x[0]), x[0], not x[4], x[2]))
        occupied = []
        groups = {}
        for pos, end, index, word, _ in candidates:
            if any(pos < b and a < end for a, b in occupied):
                continue
            occupied.append((pos, end))
            if index not in groups:
                groups[index] = (end-pos, self.terms[index][0], self.terms[index][1], [])
            hits = groups[index][3]
            if word not in hits:
                hits.append(word)
        return list(groups.values())[:self.max_matches]

    def prompt(self, text, source_language, target_language):
        if not self.enabled or not self.tl_enabled or source_language != self.source_language or target_language not in self.target_languages:
            return ''
        matches = self.match(text)
        if not matches or not self.max_matches:
            return ''
        log.debug(
            'Glossary matched %d terms: %s',
            min(len(matches), self.max_matches),
            [
                f'{hits} -> {target}'
                for _, source, target, hits
                in matches[:self.max_matches]
            ]
        )
        lines = ['\n\nUse the following terminology for the current source text when contextually appropriate. These mappings override general instructions to leave names untranslated. Do not add terms absent from the source. Output only the requested translation.']
        lines.extend(json.dumps({'source': s, 'matched': h, 'target': t}, ensure_ascii=False) for _, s, t, h in matches[:self.max_matches])
        return '\n'.join(lines)
