from dataclasses import asdict
import re

from ..textscan import map_text, normalize
from .contracts import Gloss


def encode_gloss(identifier, row, previous):
    return asdict(Gloss.decode(identifier, row, previous))


def vocabulary(entries, region, intent, moment):
    references = {}
    for row in entries.values():
        variant = Gloss(**row)
        if variant.catchment and region != variant.catchment or variant.intent and intent != variant.intent:
            continue
        if not variant.starts <= moment < variant.ends:
            continue
        references.setdefault(variant.trigger, []).append(variant)
    return references


def chosen_for(references):
    return min(references, key=lambda x: (-x.priority, not x.catchment, not x.intent, x.key))


def rewrite(source, entries, region, intent, at, *, preserve_literal=False):
    vocab = vocabulary(entries, region, intent, at)
    if not vocab:
        return normalize(source), ()
    tokens = sorted(vocab, key=lambda part: (-len(part), part))
    matcher = re.compile('|'.join(map(re.escape, tokens)))
    clean, source_spans = map_text(source)
    first, fragments, edits = 0, [], []
    for match in matcher.finditer(clean):
        lo, hi = match.span()
        start = source_spans[lo][0]
        end = source_spans[hi - 1][1]
        if start < first:
            continue
        target = chosen_for(vocab[match.group()])
        named = source[start:end]
        if (named[0].isascii() and named[0].isalnum() and lo and clean[lo - 1].isascii() and clean[lo - 1].isalnum()
                or named[-1].isascii() and named[-1].isalnum() and hi < len(clean) and clean[hi].isascii() and clean[hi].isalnum()):
            continue
        fragments.append(source[first:start])
        if target.mode == 'expand':
            fragments.append(named)
        fragments.append(target.replacement)
        edits.append(dict(rule=target.key, span=[start, end], original=named, replacement=target.replacement, mode=target.mode))
        first = end
    fragments.append(source[first:])
    return normalize(' '.join(fragments)), tuple(edits)
