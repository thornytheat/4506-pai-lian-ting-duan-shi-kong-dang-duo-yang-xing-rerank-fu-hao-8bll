from dataclasses import dataclass, field
from hashlib import sha256
import json
from ..storage import Fault, canonical, fingerprint
from .audit import Validated, load, owner_hash, previous, retry, versions
from .contracts import Binding, request_key


@dataclass
class Slip:
    identity: str
    input: object
    handled: dict
    live: Binding
    evidence: dict = field(default_factory=dict)

    def materialize(self, registry, result, output):
        return {**output, 'id': self.identity, 'query': self.input.summary(),
                'editions': Binding.for_editions(registry).summary(), 'decision': self.handled,
                'version_record': versions(registry, self.live), 'live_binding': self.live.digest(),
                'evidence': self.evidence, 'studio_slots': result}


def phase_statistics(gates, discovery, reading, settings):
    passage = {'retrieval': discovery.stats()}
    if settings.get('confidential'):
        return dict(passage, availability='VISIBLE_SCOPE_ONLY')
    passage['admission'] = gates.totals()
    values = {}
    for measure in reading.values():
        name = (measure[0] if isinstance(measure, tuple) else measure).source
        values[name] = values.get(name,0) + 1
    passage['observation_sources'] = values
    return passage


def payload(key, demand, phases, live, gates, retrieved, measures, decision, settings):
    items, view = present(decision, demand, settings)
    view['slate_audit'] = document_details(items, demand, settings)
    result = decision.summary()
    if settings['confidential'] and len(items) == 0:
        result.update(reason='INSUFFICIENT_EVIDENCE', omitted={})
    summary = phase_statistics(gates, retrieved, measures, settings)
    return Slip(key, demand, result, live, summary).materialize(phases, items, view)


def outcome_marker(ticket):
    values = (ticket['studio_slots'], ticket.get('answer'), ticket['live_binding'], ticket['query'], ticket['decision'])
    framed = canonical(values).encode()
    return sha256(b'\x01' + framed).hexdigest()


def persist(ledger, identifier, raw, actor, active, body, receipt_at):
    check = outcome_marker(body)
    body['trace'] = dict(form='studio_slots', issued_at=receipt_at, result_digest=check)
    ledger.put_receipt(identifier, owner_hash(actor), fingerprint(raw), active.digest(), body, receipt_at)
    return body


def readback(ledger, name, reader, active):
    document = Validated(reader, active).receipt(ledger, name)
    content = json.loads(document['body'])
    stamped = content.get('trace') or {}
    if stamped.get('result_digest') != outcome_marker(content):
        raise Fault('RECEIPT_MISMATCH', '这张回执的裁决摘要与已存数据不符', 409)
    return content


from ..session_slate.service import chronological_quality


def present(decision, demand, settings):
    slate = [item.summary() for item in decision.offers]
    spread = {option['detail']['provider'] for option in slate}
    return slate, {'coverage': {'providers': len(spread), **chronological_quality(decision.offers), 'bookable_intervals': [row['detail']['slot'] for row in slate]}}


def document_details(result, request, settings):
    entries = []
    for row in result:
        fields = row.get('detail', row)
        branch = {
            'slot': fields.get('slot'),
            'room': fields.get('room'),
            'provider': fields.get('provider'),
            'operation': row.get('key', row.get('source_id', row.get('id'))),
        }
        entries.append(branch)
    return {
        'region': request.region,
        'requested_minutes': request.facets.get('minutes'),
        'valid_bounds': [request.start, request.stop],
        'issues': entries,
    }
