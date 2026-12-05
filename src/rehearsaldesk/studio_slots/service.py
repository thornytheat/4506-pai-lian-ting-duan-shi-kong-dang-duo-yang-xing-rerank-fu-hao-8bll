from ..storage import Fault, Projection, amend_rows
from .contracts import Card
from .postings import overlap, revise


def ensure_domain_values(stock):
    if stock['seats'] < 1 or not 25 <= stock['max_db'] <= 125:
        raise Fault('VENUE_SPEC_MISSING', '业务属性超出登记范围')


def authorize_change(card, old):
    ensure_domain_values(card['attrs'])
    room = card['attrs']
    reserved_from = room['bookable_from']
    if reserved_from < card['starts'] or reserved_from >= card['ends'] or room['lead_minutes'] * 60 >= card['ends'] - card['starts']:
        raise Fault('EMPTY_SLOT', '公布范围不足以提供提前入场时间')
    if old and old['attrs']['room'] != room['room']:
        raise Fault('SLOT_ROOM_IMMUTABLE', '排练室更换须使用独立档期编号')


def collision(key, rows, previous):
    target = rows.get(key)
    if target and any(other != key and space['attrs']['room'] == target['attrs']['room'] and overlap(space, target)
                      for other, space in rows.items()):
        return 'DOUBLE_BOOKED_ROOM'
    return None


def amendments(current, operations, settings):
    previous = current.get('rows', {})
    retired = set(current.get('retired', []))

    def decode(key, raw, old):
        card = Card.decode(key, raw, settings['attributes']).as_entry()
        authorize_change(card, old)
        return card

    rows, accepted, rejected = amend_rows(previous, operations, decode, tombstones=retired)
    revised_ids = list(accepted)
    for key in revised_ids.copy():
        problem = collision(key, rows, previous)
        if problem:
            rejected += ({'key': key, 'reason': problem, 'message': '条目与当前版本的有效窗口冲突'},)
            revised_ids.remove(key)
            if key in previous:
                rows[key] = previous[key]
            else:
                rows.pop(key, None)
    retired.update(key for key in revised_ids if key not in rows)
    postings, metrics = revise(current.get('postings', {}), previous, rows, set(revised_ids))
    return Projection({'rows': rows, 'postings': postings, 'retired': sorted(retired), 'index_delta': metrics.summary()},
                      tuple(revised_ids), rejected)


def restored(archived, present):
    retired = set(archived.get('retired', [])) | set(present.get('retired', []))
    returning = {key: card for key, card in archived['rows'].items() if key not in retired}
    previous = present['rows']
    difference = {key for key in returning.keys() | previous.keys() if previous.get(key) != returning.get(key)}
    postings, metrics = revise(present['postings'], previous, returning, difference)
    return {'rows': returning, 'postings': postings, 'retired': sorted(retired), 'index_delta': metrics.summary()}
