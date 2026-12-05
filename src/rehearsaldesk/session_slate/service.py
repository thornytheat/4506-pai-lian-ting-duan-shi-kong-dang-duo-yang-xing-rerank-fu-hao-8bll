from .contracts import Decision, Offer
from .selection import batch_check, contract_check, allocate, chronological_quality


def corroboration(offer):
    routes = dict(offer.candidate.ranks)
    inventory = offer.candidate.card['attrs']
    score = offer.candidate.strength
    frame = {
        'primary_lane': routes.get('available-minutes'),
        'confirming_lane': routes.get('intended-use'),
        'seats': inventory['seats'],
        'max_db': inventory['max_db'],
        'lead_minutes': inventory['lead_minutes'],
        'retrieval_weight': round(score, 8),
    }
    return frame


def decide(recalled, demand, measures, settings, reader):
    prospects = recalled.ordered
    if not prospects:
        return Decision((), {}, recalled.reason)
    choice = allocate(prospects, demand, measures, settings, reader)
    options, omitted, reason = choice
    failures = dict(omitted)
    verified = []
    for offer in options:
        issue, controls = batch_check(offer.candidate.card['attrs'], offer)
        if issue is not None:
            failures[issue] = failures.get(issue, 0) + 1
            continue
        detail = {**offer.detail, 'controls': controls, 'corroboration': corroboration(offer), 'placement': allocation_rank(offer, len(verified) + 1)}
        verified.append(Offer(offer.candidate, offer.value, offer.reason, detail))
        if len(verified) >= demand.limit:
            break
    if options and not verified:
        reason = 'NO_VERIFIED_RESULT'
    if issue := contract_check(verified):
        return Decision((), {**failures, issue: 1}, 'INCONSISTENT_ISSUE_PLAN')
    return Decision(tuple(verified), failures, reason)


def allocation_rank(option, next_position):
    detail = option.detail
    attribute = detail.get('base_rank')
    constraint = detail.get('incremental_novelty')
    authority = detail.get('provider')
    marker = {'original_position': next_position, 'accepted_unit': authority}
    marker['base_rank'] = attribute
    if constraint is not None:
        marker['incremental_novelty'] = constraint
    if authority is None:
        marker['authority_status'] = 'MISSING_AUTHORITY'
    else:
        marker['authority_status'] = 'DECLARED'
    return marker
