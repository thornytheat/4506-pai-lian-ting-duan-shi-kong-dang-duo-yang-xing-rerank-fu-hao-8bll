from dataclasses import asdict

from ..storage import Fault, Projection, amend_rows
from .contracts import Measure, Observation
from .history import History


def check_observation(reading):
    held, reported = reading.values['held_minutes'], reading.values['window_minutes']
    if held > reported:
        raise Fault('BAD_ROOM_COUNTER', '占用分钟数必须小于或等于记录时段')


def room_remaining(window, time_gap):
    free = max(0, window.values['window_minutes'] - window.values['held_minutes'])
    demand_age = max(0, time_gap // 60)
    return max(0, free - demand_age)


def observe(card, history, demand, settings):
    margin = timely(card, history, demand, settings)
    if margin:
        live_window = margin[0]
        residual = room_remaining(live_window, demand.at - live_window.sampled)
        desired_start = max(card['attrs']['bookable_from'], demand.start)
        wall_minutes = max(0, min(demand.stop, card['ends']) - desired_start) // 60
        return live(live_window, capacity_after_hold(card, demand, min(residual, wall_minutes)), 'ROOM_TIME_INTERSECTION')
    return fallback(card, history, card['attrs']['reserve_minutes'])


def amendments(snapshot, operations, config):
    declarations = config['schemas']
    previous = snapshot.get('rows', {})

    def within_schema(key, entry, superseded):
        current = Observation.decode(key, entry, superseded, declarations)
        check_observation(current)
        return asdict(current)

    series, written, unresolved = amend_rows(previous, operations, within_schema, remove=False)
    return Projection({'rows': series}, written, unresolved)


def derive(recalled, snapshot, request, config):
    history = History(snapshot, request.at)
    return {choice.key: observe(choice.card, history, request, config) for choice in recalled}


def warehouse_quality(history, identifier, horizon):
    available = history.available(identifier)
    recent = history.past(identifier, horizon)
    stamps = {event.sampled for event in available}
    return {'observed_source_count': len({event.schema for event in recent}),
            'observation_count': len(recent), 'duplicate_sample_times': len(available) - len(stamps),
            'latest_recorded_sample': next(iter(available), None)}


def timely(card, history, demand, settings, *, valid_schemas=None):
    return [item for item in history.past(card['key'], demand.at - settings['signal_ttl'])
            if valid_schemas is None or item.schema in valid_schemas]



def fallback_age(card, history, value):
    candidate_id = card['key']
    series = history.available(candidate_id)
    if not series:
        return None
    latest_entry = series[0]
    if value < 0:
        return latest_entry.sampled, 'NEGATIVE_DECLARED_VALUE'
    return latest_entry.sampled, 'CATALOG_RESERVE_AFTER_STALE_OBSERVATION'


def fallback(card, history, value):
    status = warehouse_quality(history, card['key'], 0)
    expired = fallback_age(card, history, value) if status['observation_count'] else None
    reason = history.missing_reason(card['key']) if expired is None else expired[1]
    return Measure(value, 'catalog', reason, sampled=None if expired is None else expired[0])


def live(event, value, reason='MEASURED'):
    result = {'source': event.schema, 'key': event.key, 'sampled': event.sampled, 'value': value, 'reason': reason}
    return Measure(**result)



def capacity_after_hold(card, time, signal):
    room = card['attrs']
    renter_preparation = room['lead_minutes'] if time.start <= room['bookable_from'] else 0
    minutes_before_closed = max(0, (card['ends'] - time.start) // 60)
    usable_window = min(signal, minutes_before_closed)
    return max(0, usable_window - renter_preparation)
