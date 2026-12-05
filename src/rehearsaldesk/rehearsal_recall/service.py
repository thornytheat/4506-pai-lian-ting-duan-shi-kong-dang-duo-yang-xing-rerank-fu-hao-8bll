from ..textscan import tokens
from .contracts import Candidate, Retrieval
from .matching import channel_counters, fuse, lexical, matched_ratio, quorum


def domain_lanes(valid, demand, text):
    availability, activity = {}, {}
    kind = demand.facets.get('usage', 'voice')
    for key, slot in valid.items():
        timetable = slot['attrs']
        starts = max(timetable['bookable_from'], demand.start)
        weighted_minutes = (min(slot['ends'], demand.stop) - starts) / 60
        availability[key] = weighted_minutes / (1 + (starts - demand.start) / 600)
        if kind in timetable['shows']:
            activity[key] = 5 - min(4, len(timetable['shows'])) + (0.5 if key in text else 0)
    return {'available-minutes': availability, 'intended-use': activity}


def shortlist(snapshot, inventory, request, settings):
    if not inventory:
        return Retrieval((), {}, 'NO_ELIGIBLE_ENTRY')
    baseline, matched = lexical(request.terms, snapshot['postings'], inventory)
    channels = quorum({'register': baseline, **corroborate(request, inventory, domain_lanes(inventory, request, baseline))}, request, baseline)
    weights = {'register': 1.0, **settings['channels']}
    ranking = fuse(channels, constant=settings.get('rank_constant', 14), channel_weight=weights)
    top = ranking[:settings.get('recall_budget', 90)]
    output = tuple(Candidate(key, reasons, matched.get(key, ()), score, inventory[key]) for key, score, reasons in top)
    check = channel_counters(channels, output)
    return Retrieval(output, check, 'RECALLED' if output else 'NO_MATCHING_TERM')

def corroborate(request, board, proposed):
    primary_route = proposed.get('intended-use', {})
    compatible_route = proposed.get('available-minutes', {})
    label = request.facets.get('piano_kind')
    method = request.facets.get('usage')
    if label is None and method is None:
        return proposed
    evidence = batch_evidence(request, board, primary_route, compatible_route)
    selected = {}
    for lane, scores in proposed.items():
        adjusted = {}
        for identifier, point in scores.items():
            datum = evidence[identifier]
            penalty = datum['conflicting'] * 0.30
            excess = datum['alignment'] * 0.18
            if point > 0:
                adjusted[identifier] = point * (1.0 + excess - penalty)
        selected[lane] = adjusted
    return selected


def batch_evidence(request, approved, primary, compatibility):
    ideal = request.facets.get('piano_kind')
    variant = request.facets.get('usage')
    wanted = set(request.terms)
    evaluated = {}
    for key, offer in approved.items():
        profile = offer['attrs']
        common = len(wanted.intersection(tokens(profile['room'])))
        expected = ideal is not None and profile['piano_kind'] != ideal
        selector = variant is not None and variant not in profile['shows']
        agreement = ((key in primary) + (key in compatibility)) / 2
        room = max(0, profile['seats']) / (1 + max(0, profile['seats']) + profile['lead_minutes'])
        evaluated[key] = dict(alignment=agreement + min(common, 4) / 4 + room / 4,
                              conflicting=expected + selector)
    return evaluated
