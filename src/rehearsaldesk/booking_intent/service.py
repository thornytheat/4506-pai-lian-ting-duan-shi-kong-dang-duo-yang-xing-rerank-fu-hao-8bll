from types import MappingProxyType

from ..storage import Fault, Projection, amend_rows, integer, string
from ..textscan import normalize, tokens
from .contracts import Demand, interpret_filters, parse_window
from .phrases import encode_gloss, rewrite


def refine(phrase, rewritten, facets, prior):
    options = facets.copy()
    if '合唱' in phrase or '人声' in phrase:
        options.setdefault('usage', 'voice')
    if '打击' in rewritten or '排鼓' in rewritten:
        options.setdefault('usage', 'percussion')
    return options, ('排练',) if '练声' in rewritten else ()


def amendments(current, entries):
    stored_vocabulary = current.get('rows') or {}
    new_vocabulary, approved, problems = amend_rows(stored_vocabulary, entries, encode_gloss)
    return Projection(dict(rows=new_vocabulary), approved, problems)


def prepare(payload, *, clock, dictionary, settings, prior=None, prior_status='none'):
    when = integer(payload.get('at', clock), 'at')
    region = normalize(string(payload.get('region', ''), 'region', empty=True))
    intent = normalize(string(payload.get('intent', settings['intent']), 'intent', 32))
    window_start, window_end = parse_window(payload, when, intent)
    question = string(payload.get('text'), 'text', 420)
    if not tokens(question):
        raise Fault('EMPTY_QUERY', '请提供来自单据或上一轮的问题')
    words, matches = rewrite(question, dictionary.get('rows', {}), region, intent, when)
    where = interpret_filters(payload.get('filters', {}), settings['filters'])
    extracted, extra = refine(question, words, where, prior)
    combined = dict.fromkeys(tokens(words))
    for term in extra:
        combined.setdefault(term)
    truncated = tuple(combined)[:90]
    maximum = integer(payload.get('limit', 5), 'limit', 1, 20)
    return Demand(question, words, truncated, matches, region, intent, when, window_start, window_end, maximum,
                  MappingProxyType(extracted), prior_status)
