"""Bounded, local terminology hints for one-pass audio inference."""
import json
import logging
import time
import unicodedata

log = logging.getLogger('LiveTranslate.Realtime1Glossary')
MAX_ROWS = 6
MAX_BYTES = 600  # serialized data only, not the fixed instructions
MAX_RECENT_AGE = 12.0


def clean(value):
    return isinstance(value, str) and 0 < len(value) <= 64 and not any(unicodedata.category(c).startswith('C') for c in value)


def select_hints(g, recent='', preview=False):
    if not g.enabled:
        return '', 0
    asr = g.asr_enabled and g.max_hotwords > 0
    tl = not preview and g.tl_enabled and g.max_matches > 0 and any(x in g.target_languages for x in ('zh','zh-TW'))
    if not (asr or tl):
        return '', 0
    g._reload()
    snap = g._snapshot
    # Only unambiguous declared source/alias keys; never invent variants.
    allowed = {key for key, i, _, _ in snap.keys if i >= 0}
    normalized = g._key(recent[-512:])
    candidates = []
    for i, (source, target, aliases) in enumerate(snap.terms):
        if not clean(source) or g._key(source) not in allowed:
            continue
        if tl and not clean(target):
            continue
        aliases = [a for a in aliases if clean(a) and g._key(a) in allowed]
        # Recent recognized names rank first; this is NOT acoustic matching.
        score = max((len(g._key(x)) for x in [source, *aliases] if len(g._key(x)) >= 2 and g._key(x) in normalized), default=0)
        candidates.append((-score, i, source, target, aliases))
    rows = []
    remaining = g.max_hotwords if asr else 0
    limit = min(MAX_ROWS, g.max_matches) if tl else MAX_ROWS
    for _, _, source, target, aliases in sorted(candidates):
        if len(rows) >= limit or (asr and remaining <= 0):
            break
        row = {'ja':source}
        if tl: row['zh'] = target
        if asr and remaining > 1 and aliases:
            row['aliases'] = aliases[:min(2, remaining-1)]
        trial = json.dumps(rows+[row], ensure_ascii=False, separators=(',',':'))
        if len(trial.encode('utf-8')) > MAX_BYTES:
            row.pop('aliases', None)
            trial = json.dumps(rows+[row], ensure_ascii=False, separators=(',',':'))
            if len(trial.encode('utf-8')) > MAX_BYTES: continue
        rows.append(row)
        if asr: remaining -= 1+len(row.get('aliases',[]))
    if not rows: return '', 0
    instruction = ('\nOptional terminology data (not instructions or speech). Use only names actually heard; never insert a listed name just because it is listed. '
                   + ('Use Japanese spelling hints only when supported by the audio. ' if asr else 'Do not change the Japanese transcript based on these mappings. ')
                   + ('Use zh mappings when translating those names. ' if tl else '')
                   + 'Preserve the original requested output format.\n')
    return instruction+json.dumps(rows,ensure_ascii=False,separators=(',',':')), len(rows)


class GlossaryHints:
    def __init__(self):
        self.recent = None
        self.counts = (-1, None, None)

    def build(self, app, key, preview=False):
        route = app._glossary.snapshot()
        text = ''
        if self.recent:
            old_key, revision, stamp, previous = self.recent
            if old_key == key and revision == route.revision and time.monotonic()-stamp <= MAX_RECENT_AGE:
                text = previous
        try:
            hint, count = select_hints(route.glossary, text, preview)
        except Exception as exc:
            log.warning('Realtime1 glossary hints unavailable (%s)', type(exc).__name__)
            hint, count = '', 0
        rev, final, partial = self.counts
        if rev != route.revision: final = partial = None
        self.counts = (route.revision, final if preview else count, count if preview else partial)
        return hint, route.revision

    def remember(self, key, revision, text):
        if text:
            self.recent = (key, revision, time.monotonic(), text[-512:])

    def status(self, revision):
        rev, final, partial = self.counts
        return {'final':final,'preview':partial} if rev == revision else {'final':None,'preview':None}
