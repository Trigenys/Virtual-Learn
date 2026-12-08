"""Synthetic transaction contract, NOT a production transport or authentication implementation."""
import hashlib
import json
import uuid
from contextlib import contextmanager
from dataclasses import dataclass

MAX_BYTES = 8 * 1024 * 1024
class Conflict(ValueError): pass

def digest(raw): return hashlib.sha256(raw).digest()
def wire(x): return str(uuid.UUID(bytes=x))
def ident(s):
    u = uuid.UUID(s)
    if u.version != 4 or str(u) != s: raise Conflict('noncanonical UUIDv4')
    return u.bytes

def encode(obj): return json.dumps(obj, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
def pairs(items):
    result = {}
    for k, v in items:
        if k in result: raise Conflict('duplicate key')
        result[k] = v
    return result

def decode(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES: raise Conflict('payload bounds')
    try: return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=lambda x: (_ for _ in ()).throw(Conflict('nonfinite')))
    except (ValueError, RecursionError) as e: raise Conflict('invalid JSON') from e

@dataclass(frozen=True)
class Envelope:
    sender: bytes
    recipient: bytes
    message: bytes
    stream: bytes
    seq: int
    raw: bytes
    digest: bytes

@contextmanager
def transaction(db):
    if db.in_transaction: raise RuntimeError('use case owns outer transaction')
    if db.execute('PRAGMA foreign_keys').fetchone()[0] != 1 or db.execute('PRAGMA recursive_triggers').fetchone()[0] != 1: raise RuntimeError('unsafe connection')
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.execute('COMMIT')
    except BaseException:
        if db.in_transaction:
            db.execute('ROLLBACK')
        raise

def one(db, sql, args=()): return db.execute(sql, args).fetchone()

def parsed(e):
    if digest(e.raw) != e.digest: raise Conflict('payload digest mismatch')
    obj = decode(e.raw)
    keys = {'v','submission','grant','assignment','attempt','recipient','sender','revision','body','evidence'}
    if not isinstance(obj, dict) or set(obj) != keys or type(obj['v']) is not int or obj['v'] != 1: raise Conflict('unsupported fixture schema')
    try:
        ids = {k: ident(obj[k]) for k in ('submission','grant','assignment','attempt','recipient','sender','revision')}
        if ids['recipient'] != e.recipient or ids['sender'] != e.sender: raise Conflict('envelope scope mismatch')
        if not isinstance(obj['body'], str) or len(obj['body'].encode()) > 262144: raise Conflict('body bounds')
        decode(obj['body'].encode())
        if not isinstance(obj['evidence'], list) or len(obj['evidence']) > 1000: raise Conflict('evidence bounds')
        proofs = [ident(x) for x in obj['evidence']]
        if len(set(proofs)) != len(proofs): raise Conflict('duplicate evidence')
    except (ValueError, TypeError, AttributeError) as ex: raise Conflict('invalid fixture claims') from ex
    return ids, obj, proofs

def prepare(db, *, sender, recipient, message, stream, seq, submission, grant, assignment, attempt, revision):
    body = one(db, 'SELECT body,lock_version,status FROM report_revisions WHERE report_revision_id=? AND attempt_id=?', (revision,attempt))
    if not body or body[2] != 'draft': raise Conflict('draft required')
    proofs = [wire(x[0]) for x in db.execute('SELECT evidence_id FROM report_evidence WHERE report_revision_id=? ORDER BY ordinal',(revision,))]
    raw = encode(dict(v=1,submission=wire(submission),grant=wire(grant),assignment=wire(assignment),attempt=wire(attempt),recipient=wire(recipient),sender=wire(sender),revision=wire(revision),body=body[0],evidence=proofs))
    return Envelope(sender,recipient,message,stream,seq,raw,digest(raw)),body[1]

def submit(db, e, expected_version, now, fail=lambda: None):
    return _submit(db,e,expected_version,now,parsed,lambda *_: None,fail)

def _submit(db,e,expected_version,now,parse,validate_source,fail):
    ids,obj,proofs = parse(e)
    with transaction(db):
        validate_source(db,ids,obj)
        row = one(db,'SELECT body,lock_version,status FROM report_revisions WHERE report_revision_id=? AND attempt_id=?',(ids['revision'],ids['attempt']))
        actual = [x[0] for x in db.execute('SELECT evidence_id FROM report_evidence WHERE report_revision_id=? ORDER BY ordinal',(ids['revision'],))]
        if row != (obj['body'],expected_version,'draft') or actual != proofs: raise Conflict('stale draft')
        updated=db.execute("UPDATE report_revisions SET status='frozen',body_digest=?,frozen_at=?,lock_version=lock_version+1 WHERE report_revision_id=? AND lock_version=? AND status='draft'",(digest(obj['body'].encode()),now,ids['revision'],expected_version))
        if updated.rowcount != 1: raise Conflict('stale version')
        db.execute("INSERT INTO submissions VALUES(?,?,?,?,?,?,?,?,'pending_delivery')",(ids['submission'],ids['grant'],e.recipient,ids['assignment'],ids['attempt'],ids['revision'],e.digest,now))
        db.execute('INSERT INTO submission_bundles VALUES(?,?,?,?)',(ids['submission'],obj['v'],len(e.raw),e.raw))
        db.execute("INSERT INTO outbox_messages(message_id,sender_scope,recipient_scope,stream_id,seq,message_type,submission_id,state,next_attempt_at,created_at) VALUES(?,?,?,?,?,'submission',?,'pending',?,?)",(e.message,e.sender,e.recipient,e.stream,e.seq,ids['submission'],now,now))
        fail()
    return e

def stored_envelope(db, submission):
    r=one(db,'SELECT o.sender_scope,o.recipient_scope,o.message_id,o.stream_id,o.seq,b.exact_payload,s.bundle_digest FROM outbox_messages o JOIN submission_bundles b USING(submission_id) JOIN submissions s USING(submission_id) WHERE o.submission_id=?',(submission,))
    if not r: raise Conflict('unknown submission')
    return Envelope(*r)

def receive(db,e,*,authenticated_sender,local_recipient,now,sign_receipt,fail=lambda: None):
    return _receive(db,e,authenticated_sender,local_recipient,now,sign_receipt,parsed,lambda *_: None,fail)

def _receive(db,e,authenticated_sender,local_recipient,now,sign_receipt,parse,project,fail):
    # Caller must authenticate sender and local recipient independently of payload.
    if e.sender != authenticated_sender or e.recipient != local_recipient: raise Conflict('unauthenticated scope')
    ids,obj,_=parse(e)
    with transaction(db):
        owner=one(db,'SELECT a.authorized_owner FROM submission_grants g JOIN attempt_grants a ON a.assignment_id=g.assignment_id AND a.attempt_id=g.authorized_attempt_id WHERE g.grant_id=? AND g.assignment_id=? AND g.authorized_attempt_id=? AND g.recipient_scope_id=?',(ids['grant'],ids['assignment'],ids['attempt'],e.recipient))
        if owner != (e.sender,): raise Conflict('unknown or wrong slot owner')
        old=one(db,'SELECT stream_id,seq,digest,outcome_ref FROM inbox_messages WHERE receiver_scope=? AND sender_scope=? AND message_id=?',(e.recipient,e.sender,e.message))
        if old and old[:3] != (e.stream,e.seq,e.digest): raise Conflict('message identity conflict')
        stream=one(db,'SELECT message_id FROM inbox_messages WHERE receiver_scope=? AND sender_scope=? AND stream_id=? AND seq=?',(e.recipient,e.sender,e.stream,e.seq))
        if stream and stream != (e.message,): raise Conflict('stream sequence conflict')
        rows=db.execute('SELECT received_id,submission_id,grant_id,digest,assignment_id,remote_attempt_id FROM received_submissions WHERE recipient_scope_id=? AND (submission_id=? OR grant_id=?)',(e.recipient,ids['submission'],ids['grant'])).fetchall()
        if rows:
            if len(rows)!=1 or rows[0][1:]!=(ids['submission'],ids['grant'],e.digest,ids['assignment'],ids['attempt']): raise Conflict('business slot conflict')
            rid=rows[0][0]
            if one(db,'SELECT exact_payload FROM received_bundles WHERE received_id=?',(rid,))!=(e.raw,): raise Conflict('stored bytes mismatch')
            if old and old[3]!=rid: raise Conflict('message outcome conflict')
            receipt=one(db,'SELECT signed_receipt FROM acceptance_receipts WHERE received_id=?',(rid,))
            if not receipt: raise Conflict('incomplete ledger; reconcile')
            signed=receipt[0]
        else:
            if old: raise Conflict('incomplete ledger; reconcile')
            rid,receipt_id=uuid.uuid4().bytes,uuid.uuid4().bytes
            db.execute("INSERT INTO received_submissions VALUES(?,?,?,?,?,?,?,?,?,'pending_review')",(rid,e.recipient,ids['submission'],ids['grant'],ids['assignment'],ids['attempt'],e.digest,obj['v'],now))
            db.execute('INSERT INTO received_bundles VALUES(?,?,?)',(rid,e.raw,len(e.raw)))
            project(db,rid,ids,obj)
            signed=sign_receipt(encode(dict(v=1,receipt=wire(receipt_id),submission=wire(ids['submission']),recipient=wire(e.recipient),digest=e.digest.hex(),accepted_at=now)))
            db.execute('INSERT INTO acceptance_receipts VALUES(?,?,?,?,?,?)',(receipt_id,rid,e.recipient,e.digest,now,signed))
        if not old: db.execute("INSERT INTO inbox_messages VALUES(?,?,?,?,?,?,?,'accepted',?)",(e.recipient,e.sender,e.message,e.stream,e.seq,e.digest,now,rid))
        fail()
    return signed

def acknowledge(db,signed,*,verify_receipt,fail=lambda: None):
    # Verification adapter returns authenticated claims bytes or raises; no trust in raw ACK.
    if not 0 < len(signed) <= 65536: raise Conflict('receipt bounds')
    obj=decode(verify_receipt(signed))
    if not isinstance(obj,dict) or set(obj)!={'v','receipt','submission','recipient','digest','accepted_at'} or type(obj['v']) is not int or obj['v']!=1 or type(obj['accepted_at']) is not int: raise Conflict('receipt schema')
    receipt,submission,recipient=[ident(obj[k]) for k in ('receipt','submission','recipient')]
    h=bytes.fromhex(obj['digest'])
    with transaction(db):
        row=one(db,'SELECT recipient_scope_id,bundle_digest FROM submissions WHERE submission_id=?',(submission,))
        if row!=(recipient,h): raise Conflict('receipt scope/digest mismatch')
        old=one(db,'SELECT authenticated_receipt FROM delivery_receipts WHERE submission_id=?',(submission,))
        if old and old!=(signed,): raise Conflict('receipt conflict; reconcile')
        if not old: db.execute('INSERT INTO delivery_receipts VALUES(?,?,?,?,?,?)',(receipt,submission,recipient,h,obj['accepted_at'],signed))
        db.execute("UPDATE submissions SET delivery_status='received' WHERE submission_id=?",(submission,))
        if db.execute("UPDATE outbox_messages SET state='confirmed',next_attempt_at=NULL WHERE submission_id=?",(submission,)).rowcount!=1: raise Conflict('missing outbox; reconcile')
        fail()
