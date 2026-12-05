from dataclasses import asdict, dataclass

from ..storage import Fault, integer, record, sequence, string
from ..textscan import normalize


@dataclass(frozen=True, slots=True)
class Card:
    key: str
    title: str
    content: str
    aliases: tuple[str, ...]
    region: str
    family: str
    source: str
    starts: int
    ends: int
    roles: tuple[str, ...]
    attrs: dict

    @classmethod
    def decode(cls, key, raw, fields):
        start = integer(raw.get('starts'), 'starts')
        end = integer(raw.get('ends'), 'ends')
        if start >= end:
            raise Fault('EMPTY_WINDOW', '目录条目须有独立的开始与结束时刻')
        aliases = sequence(raw.get('aliases', []), 'aliases', 26)
        roles = sequence(raw.get('roles', ['public']), 'roles', 12)
        if not roles:
            raise Fault('EMPTY_AUDIENCE', '条目须明确声明公开或允许的身份')
        return cls(key, string(raw.get('title'), 'title', 145),
                   string(raw.get('content'), 'content', 6400),
                   tuple(dict.fromkeys(string(alias, 'alias', 85) for alias in aliases)),
                   normalize(string(raw.get('region'), 'region', 65)),
                   normalize(string(raw.get('family'), 'family', 65)),
                   normalize(string(raw.get('source'), 'source', 65)), start, end,
                   tuple(sorted({normalize(string(role, 'role', 40)) for role in roles})),
                   StudioInterval.from_wire(raw.get('attrs'), fields).to_wire())

    def as_entry(self):
        result = asdict(self)
        result['aliases'] = list(result['aliases'])
        result['roles'] = list(result['roles'])
        return result


@dataclass(frozen=True, slots=True)
class StudioInterval:
    room: str
    shows: tuple[str, ...]
    seats: int
    bookable_from: int
    lead_minutes: int
    reserve_minutes: int
    piano_kind: str
    max_db: int
    accessible: int

    @classmethod
    def from_wire(cls, row, spec):
        fields = record(row)
        unknown = fields.keys() - spec.keys()
        if unknown:
            raise Fault('UNKNOWN_ATTRIBUTE', '含有该业务登记册未声明的字段：' + ', '.join(sorted(unknown)))
        return cls(
            room=normalize(string(fields.get('room'), 'room', 92)),
            shows=normalized_set(fields.get('shows'), 'shows'),
            seats=integer(fields.get('seats'), 'seats', spec['seats']['min'], spec['seats']['max']),
            bookable_from=integer(fields.get('bookable_from'), 'bookable_from', spec['bookable_from']['min'], spec['bookable_from']['max']),
            lead_minutes=integer(fields.get('lead_minutes'), 'lead_minutes', spec['lead_minutes']['min'], spec['lead_minutes']['max']),
            reserve_minutes=integer(fields.get('reserve_minutes'), 'reserve_minutes', spec['reserve_minutes']['min'], spec['reserve_minutes']['max']),
            piano_kind=normalize(string(fields.get('piano_kind'), 'piano_kind', 92)),
            max_db=integer(fields.get('max_db'), 'max_db', spec['max_db']['min'], spec['max_db']['max']),
            accessible=integer(fields.get('accessible'), 'accessible', spec['accessible']['min'], spec['accessible']['max']),
        )

    def to_wire(self):
        return {
            'room': self.room,
            'shows': list(self.shows),
            'seats': self.seats,
            'bookable_from': self.bookable_from,
            'lead_minutes': self.lead_minutes,
            'reserve_minutes': self.reserve_minutes,
            'piano_kind': self.piano_kind,
            'max_db': self.max_db,
            'accessible': self.accessible,
        }


def normalized_set(values, label):
    allowed = {normalize(string(item, label, 85)) for item in sequence(values, label, 16)}
    return tuple(sorted(allowed))
