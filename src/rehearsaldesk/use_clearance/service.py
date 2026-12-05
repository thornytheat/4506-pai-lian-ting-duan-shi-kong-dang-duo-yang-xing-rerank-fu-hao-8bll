from ..storage import Projection, amend_rows, fingerprint
from .eligibility import GateResult, active, denial, encode, interval_diagnostics, permissions


def domain_limit(slot, card, request):
    if request.facets.get('usage', 'voice') not in slot['shows']:
        return 'ROOM_USE_BLOCKED'
    if request.facets.get('people', 4) > slot['seats']:
        return 'SEATING_CAPACITY'
    earliest = max(request.start, slot['bookable_from'], request.at + slot['lead_minutes'] * 60)
    deadline = min(request.stop, card['ends'])
    if (deadline - earliest) // 60 < request.facets.get('minutes', 30):
        return 'SLOT_TOO_SHORT'
    return specialist_review(slot, card, request)


def specialist_review(room, card, demand):
    audience = demand.facets
    if audience.get('needs_piano') and room['piano_kind'] == 'none':
        return 'NO_PIANO_ON_SITE'
    if audience.get('sound_db') is not None and room['max_db'] < audience['sound_db']:
        return 'SOUND_CAP'
    if audience.get('step_free') and not room['accessible']:
        return 'STAIRS_AT_ENTRY'
    return None


def amendments(current, operations):
    rows, accepted, rejected = amend_rows(current.get('rows', {}), operations, encode)
    return Projection({'rows': rows}, accepted, rejected)


def restrict(rows, book, demand, reader, clock, *, confidential=False):
    grants, bans = permissions(book.get('rows', {}), reader, clock)
    valid, denied = {}, {}
    for key, card in rows.items():
        reason = denial(card, demand, reader, grants, bans, clock)
        if reason is None and confidential and not card['starts'] <= clock < card['ends']:
            reason = 'DOCUMENT_EXPIRED'
        if reason is None:
            reason = domain_limit(card['attrs'], card, demand)
        if reason is not None:
            denied[key] = reason
        else:
            valid[key] = card
    return GateResult(valid, denied, {**interval_diagnostics(valid, denied, demand),
                      **restriction_summary(demand, denied)})


def live_window(rows, policy, reader, clock):
    grants, bans = permissions(policy.get('rows', {}), reader, clock)
    blocked = [ban.key for ban in bans if active(ban, clock, clock + 1)]
    visible = sorted(key for key, card in rows.items() if card['starts'] <= clock < card['ends']
                     and set(card['roles']).intersection(reader.roles)
                     and (not card['attrs'].get('scope') or card['attrs']['scope'] in grants))
    return fingerprint({'active_documents': visible, 'active_blocks': blocked, 'granted_scopes': sorted(grants)})


def restriction_summary(request, verdict):
    facets = ('needs_piano', 'sound_db', 'step_free',)
    active = {item: request.facets[item] for item in facets if item in request.facets}
    return {'additional_filters': active,
            'evaluated': sum(1 for reason in verdict.values() if reason not in ('AUDIENCE','SCOPE'))}
