import time
from dataclasses import dataclass

from .operations import Operations
from .settings import configuration, default_sample, read
from .storage import CHANNELS, Database, Fault, integer, record, string
from .use_clearance.contracts import Reader
from .use_clearance import service as access
from .session_slate import service as decision
from .booking_intent import service as intake
from .booking_trace import service as slips
from .rehearsal_recall import service as recall
from .room_occupancy import service as features


@dataclass
class Views:
    known: dict
    queried: dict

    @classmethod
    def capture(cls, ledger, server_time, requested, confined):
        versions = cls.editions(ledger, server_time)
        wanted = versions.copy() if confined or requested == server_time else cls.editions(ledger, requested)
        wanted.update(policy=versions['policy'])
        return cls(versions, wanted)

    @staticmethod
    def editions(ledger, at):
        stamps = {}
        for kind in CHANNELS:
            edition = ledger.edition(kind, at=at)
            if edition is None:
                raise Fault('NO_ACTIVE_EDITION', f'{kind} 在该时刻还未启用', 409)
            stamps[kind] = edition
        return stamps

    def catalog(self):
        current, historical = self.known['catalog'], self.queried['catalog']
        if current.revision == historical.revision:
            return current.data
        retained = frozenset(current.data['retired'])
        safe = {key: row for key, row in historical.data['rows'].items() if key not in retained}
        return dict(historical.data, rows=safe)

    def bind(self, reader, now, confined):
        visible = ''
        if confined:
            visible = access.live_window(self.known['catalog'].data['rows'], self.known['policy'].data, reader, now)
        return slips.Binding.for_editions(self.known, window=visible)


class SearchDesk:
    def __init__(self, db_path, clock=None):
        self.settings = configuration()
        self.store = Database(db_path)
        self.now = clock if clock is not None else lambda: int(time.time())
        self.operations = Operations(self.settings)
        self.confined = self.settings['confidential']

    def seed(self, file=None):
        document = read(file if file else default_sample())
        with self.store.transaction(write=True) as session:
            return self.operations.seed(session, document)

    def apply(self, action, payload):
        with self.store.transaction(write=True) as session:
            return self.operations.apply(session, action, payload)

    def editions(self, channel=None):
        groups = CHANNELS if channel is None else (channel,)
        if any(group not in CHANNELS for group in groups):
            raise Fault('UNKNOWN_CHANNEL', '册名不属于此业务系统', 404)
        with self.store.transaction(read=True) as session:
            return {group: session.chronology(group) for group in groups}

    def query(self, body, reader=Reader()):
        message = record(body)
        now = self.now()
        when = integer(message.get('at', now), 'at')
        if when > now:
            raise Fault('FUTURE_QUERY', '不出具未来时点的业务判断')
        if self.confined:
            when = now
        identifier = slips.request_key(message)
        with self.store.transaction(write=True) as session:
            versions = Views.capture(session, now, when, self.confined)
            binding = versions.bind(reader, now, self.confined)
            duplicate = slips.retry(session, identifier, message, reader, binding)
            if duplicate is not None:
                return duplicate
            history = message.get('prior')
            if history is not None:
                if not self.confined:
                    raise Fault('UNSUPPORTED_CONTEXT', '当前业务不处理续问')
                history = string(history, 'prior', 90)
            prior, availability = slips.previous(session, history, reader, binding)
            response = self.candidate_response(versions, reader, identifier, message, (now, when), binding, prior, availability)
            return slips.persist(session, identifier, message, reader, binding, response, now)

    def candidate_response(self, versions, reader, identifier, message, clocks, binding, prior, availability):
        now, today = clocks
        channel = versions.queried
        demand = intake.prepare(dict(message, at=today), clock=now, dictionary=channel['dictionary'].data,
                                settings=self.settings, prior=prior, prior_status=availability)
        index = versions.catalog()
        gate = access.restrict(index['rows'], channel['policy'].data, demand, reader, now, confidential=self.confined)
        candidates = recall.shortlist(index, gate.valid, demand, self.settings)
        derived = features.derive(candidates.ordered, channel['signals'].data, demand, self.settings)
        outcome = decision.decide(candidates, demand, derived, self.settings, reader)
        return slips.payload(identifier, demand, channel, binding, gate, candidates, derived, outcome, self.settings)

    def receipt(self, identifier, reader=Reader()):
        current = self.now()
        with self.store.transaction(read=True) as session:
            manifest = Views.capture(session, current, current, self.confined)
            return slips.readback(session, identifier, reader, manifest.bind(reader, current, self.confined))
