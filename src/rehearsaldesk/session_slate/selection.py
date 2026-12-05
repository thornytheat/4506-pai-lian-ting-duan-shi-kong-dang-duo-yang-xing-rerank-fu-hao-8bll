from collections import Counter

from .contracts import Decision, Offer


def novelty(entry, selected):
    if not selected:
        return 1.0
    begin, end = entry.detail['slot']
    neighborhood = entry.candidate.card['region']
    return min(0.65 * (neighborhood != other.candidate.card['region']) + 0.35 * (
        1 - max(0, min(end, other.detail['slot'][1]) - max(begin, other.detail['slot'][0])) /
        max(1, max(end, other.detail['slot'][1]) - min(begin, other.detail['slot'][0]))) for other in selected)


def allocate(prospects, demand, measures, settings, reader):
    pool, reason = [], Counter()
    need = demand.facets.get('minutes', 30)
    for candidate in prospects:
        slot = candidate.card
        room = slot['attrs']
        observation = measures[candidate.key]
        open_time = max(demand.start, room['bookable_from'], demand.at + room['lead_minutes'] * 60)
        end = min(demand.stop, slot['ends'])
        if observation.value < need or open_time + need * 60 > end:
            reason['ROOM_NO_LONGER_FREE'] += 1
            continue
        quality = 0.35 / (1 + (open_time - demand.start) / 900)
        quality += 0.18 * min(1, observation.value / (2 * need)) + candidate.strength * 2
        detail = {'slot': [open_time, open_time + need * 60], 'room': room['room'], 'provider': slot['source'],
                  'occupancy': observation.summary(), 'base_rank': round(quality, 8)}
        pool.append(Offer(candidate, quality, 'SLOT_AVAILABLE', detail))
    original = pool.copy()
    results, loads = [], Counter()
    while pool and len(results) < demand.limit:
        pool.sort(key=lambda item: (-(item.value + 0.24 * novelty(item, results)), item.detail['slot'], item.candidate.key))
        choice = pool.pop(0)
        supplier = choice.detail['provider']
        if loads[supplier] >= settings['provider_cap']:
            reason['PROVIDER_CAP'] += 1
            continue
        score = round(novelty(choice, results), 8)
        results.append(Offer(choice.candidate, choice.value + 0.24 * score, 'TIME_AND_PROVIDER_COVERAGE',
                             {**choice.detail, 'incremental_novelty': score}))
        loads[supplier] += 1
    backup = replacement_plan(results, original, (demand.start, demand.stop))
    results = [Offer(item.candidate, item.value, item.reason, {**item.detail, 'backup': backup.get(item.candidate.key)}) for item in results]
    return results, reason, 'DIVERSE_SLOTS' if results else 'NO_OPEN_SLOT'


def replacement_plan(slate, alternatives, period):
    """Find the earliest valid substitute when a recommended room is withdrawn."""
    replacements = {}
    reserved = {entry.candidate.key for entry in slate}
    alternatives = [entry for entry in alternatives if entry.candidate.key not in reserved]
    for item in slate:
        start, stop = item.detail['slot']
        permitted = []
        for option in alternatives:
            window = option.detail['slot']
            if option.detail['provider'] == item.detail['provider'] or window[1] > period[1]:
                continue
            shift = abs(window[0] - start) + abs(window[1] - stop)
            permitted.append((shift, -option.value, option.candidate.key, window))
        if not permitted:
            continue
        delay, _, standby, window = min(permitted)
        replacements[item.candidate.key] = {'fallback_room': standby, 'difference_seconds': delay // 2, 'slot': window}
    return replacements


def chronological_quality(offers):
    if not offers:
        return dict(span_seconds=0, covered_seconds=0)
    bounds = sorted(item.detail['slot'] for item in offers)
    start, stop = bounds[0]
    occupied = 0
    for arrival, leave in bounds[1:]:
        if arrival > stop:
            occupied += stop - start
            start = arrival
        stop = max(stop, leave)
    return {'span_seconds': stop - bounds[0][0], 'covered_seconds': occupied + stop - start}


def batch_check(room, offer):
    first, end = offer.detail['slot']
    prepare_at = first - room['lead_minutes'] * 60
    allowed = {'prepare_at': prepare_at, 'release_at': end, 'stair_free': bool(room['accessible']),
               'sound_limit_db': room['max_db'], 'room_capacity': room['seats']}
    if end <= first or prepare_at < 0:
        return 'REHEARSAL_TIMELINE_INVALID', allowed
    return None, allowed


def contract_check(options):
    hours = {}
    for offer in options:
        room = offer.detail['room']
        proposed = offer.detail['slot']
        occupied = hours.setdefault(room, [])
        if any(left < proposed[1] and proposed[0] < right for left, right in occupied):
            return 'ROOM_TIMES_OVERLAP'
        occupied.append(proposed)
    return None
