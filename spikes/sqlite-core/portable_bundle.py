"""Portable bundle v2 structural spike; no production signature/metrology claims."""
import math
import re
import struct
import exchange_spike as x

# Ordered, closed fields: u=UUID, h=hash, n=nonnegative int64, i=int64,
# f=binary64 bits, s=bounded text, j=bounded JSON text, b=bounded hex bytes.
# '?' means nullable. Field names are static SQL identifiers, not external input.
CONTENT='pack_code:s pack_version:s pack_digest:h experiment_code:s experiment_version:s variant_code:s rubric_ref:s manifest_ref:h'
PROOF='evidence_id:u attempt_id:u run_id:u epoch_id:u revision_number:n instrument_entity_id:s component_slot:s measurement_channel_id:s reading_sequence:n capture_command_id:u quantity_code:s unit_code:s model_value:f? displayed_value:f? displayed_text:s reading_status:s context_schema_version:n instrument_context:j simulation_time:f captured_at:i'
RUN='run_id:u attempt_id:u manifest_id:u resolved_dependency_digest:h runtime_version:s schema_version:n payload_digest:h immutable_payload:b'
EPOCH='epoch_id:u run_id:u origin_epoch_id:u? origin_revision:n? origin_checkpoint_digest:h?'
OBS='observation_id:u attempt_id:u evidence_id:u? prompt_ref:s? value_type:s typed_value:j? unit_code:s? text:t? recorded_at:i lock_version:n'
LINK='evidence_id:u purpose:s ordinal:n'
MEMBER='member_id:u ordinal:n'
REPORT='revision_number:n schema_version:n'
MAX_ROWS=1000

def fields(spec): return [tuple(p.split(':')) for p in spec.split()]
def cols(spec): return ','.join(k for k,_ in fields(spec))
def check(cond,why):
    if not cond: raise x.Conflict(why)

def bounded_json(text,limit=32768):
    check(type(text) is str and 0<len(text.encode('utf-8'))<=limit,'JSON bounds')
    obj=x.decode(text.encode('utf-8'));todo=[(obj,0)];count=0
    while todo:
        value,depth=todo.pop();count+=1
        check(depth<=24 and count<=20000,'JSON complexity')
        if type(value) is float: check(math.isfinite(value),'nonfinite nested JSON')
        elif type(value) is int: check(-2**63<=value<2**63,'nested integer range')
        elif type(value) is str: value.encode('utf-8')
        elif type(value) is list: todo.extend((v,depth+1) for v in value)
        elif type(value) is dict:
            for k,v in value.items(): k.encode('utf-8');todo.append((v,depth+1))
    return obj

def decode_field(kind,value):
    if kind.endswith('?'):
        if value is None: return None
        kind=kind[:-1]
    check(type(value) is str,'wire scalar must be string')
    if kind=='u': return x.ident(value)
    if kind in ('h','b','f'):
        limit={'h':64,'b':524288,'f':16}[kind]
        check(0<len(value)<=limit and len(value)%2==0 and re.fullmatch('[0-9a-f]+',value),'hex bounds')
        if kind!='b': check(len(value)==limit,'hex length')
        raw=bytes.fromhex(value)
        if kind=='f':
            num=struct.unpack('>d',raw)[0];check(math.isfinite(num),'nonfinite measurement');return num
        return raw
    if kind in ('n','i'):
        check(len(value)<=20 and re.fullmatch(r'0|-?[1-9][0-9]*',value),'int64 format')
        n=int(value);check((0 if kind=='n' else -2**63)<=n<2**63,'int64 range');return n
    if kind=='j': bounded_json(value);return value
    check(kind in ('s','t') and (1 if kind=='s' else 0)<=len(value.encode('utf-8'))<=(512 if kind=='s' else 32768),'text bounds');return value

def encode_field(kind,v):
    if v is None: check(kind.endswith('?'),'unexpected NULL');return None
    kind=kind.rstrip('?')
    if kind=='u': return x.wire(v)
    if kind in ('b','h'): return v.hex()
    if kind=='f': return struct.pack('>d',v).hex()
    return str(v)

def record(spec,row): return {k:encode_field(t,v) for (k,t),v in zip(fields(spec),row,strict=True)}
def validate_record(spec,row):
    check(type(row) is dict and set(row)=={k for k,_ in fields(spec)},'record fields')
    return {k:decode_field(t,row[k]) for k,t in fields(spec)}
def list_rows(spec,rows,key):
    check(type(rows) is list and len(rows)<=MAX_ROWS,'row bounds')
    parsed=[validate_record(spec,row) for row in rows]
    result={r[key]:r for r in parsed};check(len(result)==len(parsed),'duplicate record');return result

def select(db,spec,source,args):
    rows=db.execute('SELECT '+cols(spec)+' '+source+' LIMIT 1001',args).fetchall()
    check(len(rows)<=MAX_ROWS,'snapshot exceeds row limit');return [record(spec,r) for r in rows]

def content(db,assignment):
    row=x.one(db,'SELECT '+cols(CONTENT)+' FROM content_references c JOIN session_assignments a ON a.content_reference_id=c.reference_id WHERE a.assignment_id=?',(assignment,))
    check(row is not None,'unknown content');return record(CONTENT,row)

def members(db,assignment):
    return select(db,MEMBER,'FROM session_group_members WHERE group_id=(SELECT group_id FROM session_assignments WHERE assignment_id=?) ORDER BY ordinal',(assignment,))

def snapshot(db,ids):
    a,r,t=ids['assignment'],ids['revision'],ids['attempt']
    check(x.one(db,'SELECT 1 FROM experiment_attempts WHERE attempt_id=? AND assignment_id=?',(t,a)) is not None,'attempt scope')
    report=x.one(db,'SELECT revision_number,schema_version,body FROM report_revisions WHERE report_revision_id=? AND attempt_id=?',(r,t))
    check(report is not None,'missing report')
    links=select(db,LINK,'FROM report_evidence WHERE report_revision_id=? ORDER BY ordinal',(r,))
    observations=select(db,OBS,'FROM student_observations WHERE attempt_id=? ORDER BY observation_id',(t,))
    proof_ids=sorted({x.ident(z['evidence_id']) for z in links+observations if z['evidence_id'] is not None})
    check(len(proof_ids)<=MAX_ROWS,'too many proofs')
    evidence=[];runs={};epochs={}
    for pid in proof_ids:
        row=x.one(db,'SELECT '+cols(PROOF)+' FROM measurement_evidence WHERE evidence_id=? AND attempt_id=?',(pid,t))
        check(row is not None,'missing evidence');p=record(PROOF,row);evidence.append(p)
        run=x.ident(p['run_id']);epoch=x.ident(p['epoch_id'])
        if run not in runs:
            row=x.one(db,'SELECT r.run_id,r.attempt_id,m.manifest_id,m.resolved_dependency_digest,m.runtime_version,m.schema_version,m.payload_digest,m.immutable_payload FROM simulation_runs r JOIN run_execution_manifests m ON m.manifest_id=r.execution_manifest_id JOIN session_assignments a ON a.assignment_id=? AND a.content_reference_id=m.content_reference_id WHERE r.run_id=? AND r.attempt_id=?',(a,run,t))
            check(row is not None,'manifest content mismatch');runs[run]=record(RUN,row)
        if epoch not in epochs:
            row=x.one(db,'SELECT '+cols(EPOCH)+' FROM execution_epochs WHERE epoch_id=? AND run_id=?',(epoch,run))
            check(row is not None,'missing epoch');epochs[epoch]=record(EPOCH,row)
    grant=x.one(db,'SELECT supersedes_submission_id FROM submission_grants WHERE grant_id=? AND assignment_id=? AND authorized_attempt_id=? AND recipient_scope_id=?',(ids['grant'],a,t,ids['recipient']))
    check(grant is not None,'grant scope')
    return dict(supersedes_submission_id=x.wire(grant[0]) if grant[0] is not None else None,body=report[2],report=record(REPORT,report[:2]),content=content(db,a),members=members(db,a),links=links,observations=observations,evidence=evidence,runs=[runs[k] for k in sorted(runs)],epochs=[epochs[k] for k in sorted(epochs)])

def parse(envelope):
    check(x.digest(envelope.raw)==envelope.digest,'digest mismatch')
    obj=x.decode(envelope.raw)
    keys=('submission','grant','assignment','attempt','recipient','sender','revision')
    payload=('supersedes_submission_id','body','report','content','members','links','observations','evidence','runs','epochs')
    check(type(obj) is dict and set(obj)==set(keys+payload+('v',)) and type(obj['v']) is int and obj['v']==2,'unsupported bundle schema')
    try:
        ids={k:x.ident(obj[k]) for k in keys};check(ids['sender']==envelope.sender and ids['recipient']==envelope.recipient,'scope mismatch')
        if obj['supersedes_submission_id'] is not None: check(x.ident(obj['supersedes_submission_id'])!=ids['submission'],'self supersession')
        bounded_json(obj['body'],262144);validate_record(REPORT,obj['report']);validate_record(CONTENT,obj['content'])
        mem=list_rows(MEMBER,obj['members'],'member_id');check(0<len(mem)<=3 and len({p['ordinal'] for p in mem.values()})==len(mem),'participant ordinals')
        proofs=list_rows(PROOF,obj['evidence'],'evidence_id');runs=list_rows(RUN,obj['runs'],'run_id');epochs=list_rows(EPOCH,obj['epochs'],'epoch_id');observations=list_rows(OBS,obj['observations'],'observation_id')
        check(type(obj['links']) is list and len(obj['links'])<=MAX_ROWS,'link bounds');links=[validate_record(LINK,z) for z in obj['links']]
        check(len({z['ordinal'] for z in links})==len(links) and len({(z['evidence_id'],z['purpose']) for z in links})==len(links),'duplicate link')
        check([z['ordinal'] for z in links]==sorted(z['ordinal'] for z in links),'link order')
        refs={z['evidence_id'] for z in links}|{z['evidence_id'] for z in observations.values() if z['evidence_id'] is not None}
        check(refs==set(proofs),'proof coverage');check(all(z['attempt_id']==ids['attempt'] for z in observations.values()),'observation scope')
        check({z['run_id'] for z in proofs.values()}==set(runs) and {z['epoch_id'] for z in proofs.values()}==set(epochs),'provenance coverage')
        for run in runs.values(): check(run['attempt_id']==ids['attempt'] and x.digest(run['immutable_payload'])==run['payload_digest'],'manifest integrity/scope')
        for ep in epochs.values():
            origin=(ep['origin_epoch_id'],ep['origin_revision'],ep['origin_checkpoint_digest']);check(ep['run_id'] in runs and (all(z is None for z in origin) or all(z is not None for z in origin)) and ep['origin_epoch_id']!=ep['epoch_id'],'epoch origin')
        for ep in epochs.values():
            seen={ep['epoch_id']};origin=ep['origin_epoch_id']
            while origin in epochs:
                check(origin not in seen and epochs[origin]['run_id']==ep['run_id'],'epoch lineage conflict');seen.add(origin);origin=epochs[origin]['origin_epoch_id']
        for p in proofs.values(): check(p['attempt_id']==ids['attempt'] and epochs[p['epoch_id']]['run_id']==p['run_id'] and p['simulation_time']>=0,'measurement scope')
        check(len({(z['run_id'],z['epoch_id'],z['capture_command_id']) for z in proofs.values()})==len(proofs),'duplicate capture')
    except (ValueError,TypeError,AttributeError,KeyError,OverflowError) as e: raise x.Conflict('invalid portable claims') from e
    return ids,obj,[z['evidence_id'] for z in links]

def prepare(db,**kw):
    ids={k:kw[k] for k in ('submission','grant','assignment','attempt','recipient','sender','revision')}
    row=x.one(db,"SELECT lock_version FROM report_revisions WHERE report_revision_id=? AND attempt_id=? AND status='draft'",(ids['revision'],ids['attempt']))
    check(row is not None,'draft required');obj={k:x.wire(v) for k,v in ids.items()};obj.update(v=2,**snapshot(db,ids));raw=x.encode(obj)
    e=x.Envelope(kw['sender'],kw['recipient'],kw['message'],kw['stream'],kw['seq'],raw,x.digest(raw));parse(e);return e,row[0]

def validate_source(db,ids,obj):
    check(all(obj[k]==v for k,v in snapshot(db,ids).items()),'stale portable snapshot')

def submit(db,e,expected_version,now,fail=lambda:None):
    return x._submit(db,e,expected_version,now,parse,validate_source,fail)

def project(db,rid,ids,obj):
    check(obj['content']==content(db,ids['assignment']) and obj['members']==members(db,ids['assignment']),'receiver content/group scope mismatch')
    expected=x.one(db,'SELECT supersedes_submission_id FROM submission_grants WHERE grant_id=?',(ids['grant'],))
    check(expected is not None and (x.wire(expected[0]) if expected[0] is not None else None)==obj['supersedes_submission_id'],'correction lineage mismatch')
    for member in obj['members']:
        mid=x.ident(member['member_id']);snap=x.one(db,'SELECT participant_snapshot FROM session_group_members WHERE member_id=?',(mid,))[0]
        db.execute('INSERT INTO received_participants VALUES(?,?,?)',(rid,mid,snap))
    for ordinal,p in enumerate(obj['evidence']):
        db.execute('INSERT INTO received_evidence VALUES(?,?,?,?,?,?,?,?)',(rid,x.ident(p['evidence_id']),p['quantity_code'],p['unit_code'],p['displayed_text'],p['reading_status'],ordinal,x.encode(p).decode('utf-8')))

def receive(db,e,*,authenticated_sender,local_recipient,now,sign_receipt,fail=lambda:None):
    return x._receive(db,e,authenticated_sender,local_recipient,now,sign_receipt,parse,project,fail)
