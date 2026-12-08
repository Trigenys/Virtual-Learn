"""ST12 P-03 candidate inventory, no destructive or export capability.

The real policy_versions ledger has no approval proof. Its presence/digest
does not authorize any lifecycle operation. All observed records retained.
Only aggregate diagnostics are returned; no payload, personal ID or digest
of student content is emitted. Trusted offline/reader snapshot only.
"""
import hashlib
import json

from local_cas import StorageError

POLICY_VERSION='P-03/V3.2/candidate-1'
POLICY_SOURCE_BLOB='5e427c33387f2b80bbf29ff32638718f01748af7'
MAX_ROWS=100000
# Values faithfully transcribed from P-03, not enforced timers or law.
CANDIDATE={
    'checkpoints': {'active_valid_keep':2,'closed_days_if_useful':30},
    'scientific_journal': {'closed_days':30},
    'student_confirmed_bundle': {'closed_days_min':30,'reconciliation_required':True},
    'official_school_record': {'current_school_year':True,'months_after_close':12},
    'quarantine': {'resolved_days':7},
    'automatic_retry': {'closed_days':30},
    'logs': {'days':14,'bytes':20*1024*1024},
    'teacher_backup': {'daily':7,'weekly':4,'restore_test_monthly':True},
}
BLOCKERS=('policy-not-ratified','approval-authority-unqualified',
          'external-holds-and-reconciliation-unqualified',
          'purge-not-authorized','export-not-authorized')


def policy_record():
    record=dict(version=POLICY_VERSION,source_blob=POLICY_SOURCE_BLOB,
                status='PROPOSED',legal_obligation=False,
                settings=CANDIDATE)
    raw=json.dumps(record,sort_keys=True,separators=(',',':')).encode()
    return dict(json.loads(raw),digest=hashlib.sha256(raw).hexdigest())


def inspect_retention(db,profile):
    if profile not in ('A','S','T') or not db.in_transaction or db.execute('PRAGMA query_only').fetchone()!=(1,):
        raise StorageError('retention requires read-only profile snapshot')
    # Never infer approval from a policy row or elapsed time. Aggregate only.
    report={}
    total=0

    def scan(name,sql):
        nonlocal total
        n=0
        for _ in db.execute(sql+' LIMIT ?', (MAX_ROWS+1,)):
            n+=1;total+=1
            if total>MAX_ROWS: raise StorageError('retention scan bound')
        report[name]=n

    scan('policy_versions','SELECT 1 FROM policy_versions')
    scan('assignments','SELECT 1 FROM session_assignments')
    if profile in ('A','S'):
        scan('attempts','SELECT 1 FROM experiment_attempts')
        scan('unsubmitted_attempts','SELECT 1 FROM experiment_attempts a WHERE NOT EXISTS(SELECT 1 FROM submissions s WHERE s.attempt_id=a.attempt_id)')
        scan('submissions','SELECT 1 FROM submissions')
        scan('unconfirmed_submissions',"""SELECT 1 FROM submissions s
            LEFT JOIN outbox_messages o USING(submission_id)
            LEFT JOIN delivery_receipts r USING(submission_id)
            WHERE s.delivery_status<>'received' OR o.state IS NULL OR o.state<>'confirmed' OR r.receipt_id IS NULL""")
        scan('confirmed_still_retained',"""SELECT 1 FROM submissions s
            JOIN outbox_messages o USING(submission_id)
            JOIN delivery_receipts r USING(submission_id)
            WHERE s.delivery_status='received' AND o.state='confirmed'""")
        scan('checkpoints','SELECT 1 FROM state_checkpoints')
        scan('scientific_evidence','SELECT 1 FROM measurement_evidence')
        scan('report_revisions','SELECT 1 FROM report_revisions')
        scan('outbox','SELECT 1 FROM outbox_messages')
        scan('delivery_receipts','SELECT 1 FROM delivery_receipts')
    if profile in ('A','T'):
        scan('received_submissions','SELECT 1 FROM received_submissions')
        scan('inbox','SELECT 1 FROM inbox_messages')
        scan('acceptance_receipts','SELECT 1 FROM acceptance_receipts')
    if profile=='T':
        scan('official_selections','SELECT 1 FROM official_submission_selections')
        scan('selection_history','SELECT 1 FROM selection_history')
        scan('evaluations','SELECT 1 FROM evaluations')
        scan('evaluation_revisions','SELECT 1 FROM evaluation_revisions')
        scan('individual_results','SELECT 1 FROM individual_results')
        scan('received_evidence','SELECT 1 FROM received_evidence')
        scan('grade_publications','SELECT 1 FROM grade_publications')
    return dict(policy=policy_record(),profile=profile,counts=report,
                disposition='retain-all',blockers=list(BLOCKERS),
                complete=False,delete_authorized=False,export_authorized=False,
                quota_release_authorized=False)


def inspect_offline(installation):
    """Reuse the DC03 owner and DB06 history check for a real installation."""
    from contextlib import closing
    from pathlib import Path
    import sqlite3
    import migration_runner as runner
    from dc03_runtime import maintenance
    with maintenance(installation) as dbpath:
        path=Path(dbpath).absolute()
        if path.parent!=Path(installation.root).absolute():
            raise StorageError('retention installation layout')
        profile=next((k for k,v in runner.APPLICATION_ID.items()
                      if v==installation.application_id),None)
        if profile is None:
            raise StorageError('unknown retention profile')
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,autocommit=True)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            try:
                if runner.inspect(db,profile)[1]!=installation.version or installation.version<9:
                    raise StorageError('retention schema version mismatch')
                return inspect_retention(db,profile)
            finally:
                db.execute('ROLLBACK')


# Proposed authority matrix. This is a reviewable model, not an access
# control provider. Scope and role assertions are synthetic inputs only.
MATRIX_VERSION='P-03/authority/candidate-1'
# Exact scope kinds, no implicit inheritance from school/installation.
# Entries express who MAY REQUEST review, never who may perform a mutation.
_RULES=(
    ('unsubmitted_work','assignment','student','export-review'),
    ('unsubmitted_work','assignment','teacher','export-review'),
    ('pending_submission','assignment','student','export-review'),
    ('pending_submission','assignment','teacher','export-review'),
    ('confirmed_bundle','assignment','student','export-review'),
    ('confirmed_bundle','assignment','teacher','export-review'),
    ('confirmed_bundle','assignment','retention_officer','purge-review'),
    ('official_school_record','assignment','teacher','export-review'),
    ('official_school_record','assignment','retention_officer','archive-review'),
    ('official_school_record','assignment','retention_officer','purge-review'),
    ('scientific_evidence','assignment','student','export-review'),
    ('scientific_evidence','assignment','teacher','export-review'),
    ('checkpoint','assignment','retention_officer','purge-review'),
    ('scientific_journal','assignment','retention_officer','purge-review'),
    ('exchange_ledger','session','retention_officer','compact-review'),
    ('quarantine','installation','retention_officer','purge-review'),
    ('diagnostic_log','installation','operator','rotate-review'),
    ('teacher_backup','installation','operator','restore-review'),
    ('teacher_backup','installation','retention_officer','rotation-review'),
    ('pack_asset','installation','operator','gc-review'),
)
_PROTECTED=('unsubmitted_work','pending_submission')
_SCOPE_KINDS=('assignment','session','installation')


def authority_matrix():
    """Fresh, versioned representation pinned to the existing policy digest."""
    record=dict(version=MATRIX_VERSION,policy_digest=policy_record()['digest'],
                source_blob=POLICY_SOURCE_BLOB,status='PROPOSED',
                rules=[dict(category=c,scope=s,role=r,request=a) for c,s,r,a in _RULES],
                default='deny',authority_provider_qualified=False)
    raw=json.dumps(record,sort_keys=True,separators=(',',':')).encode('ascii')
    return dict(json.loads(raw),digest=hashlib.sha256(raw).hexdigest())


def _scope_valid(scope):
    # (kind, installation-id, exact object-id). Opaque UUID bytes, not names.
    # An installation scope uses the same identity in both positions.
    return (type(scope) is tuple and len(scope)==3 and type(scope[0]) is str
            and scope[0] in _SCOPE_KINDS and all(type(v) is bytes and
            len(v)==16 and v!=bytes(16) for v in scope[1:])
            and (scope[0]!='installation' or scope[1]==scope[2]))


def assess_authority(*,category,request,role,actor_scope,target_scope,
                     policy_digest,matrix_digest,claimed_status='PROPOSED',
                     protected=False,hold=False):
    """Pure candidate decision. Never grants actual permissions.

    Exact match of caller-provided fixture scopes demonstrates a rule shape
    only. Real identity, school membership, ownership, holds, reconciliation
    and approval must come from qualified authorities in later increments.
    Caller claims of ratification are rejected, not promoted to approval.
    Output intentionally excludes scope ids and payloads.
    """
    matrix=authority_matrix()
    blockers=set(BLOCKERS)
    reasons=[]
    strings=(category,request,role,policy_digest,matrix_digest,claimed_status)
    valid=all(type(v) is str and 0<len(v)<=128 for v in strings)
    if not valid or type(protected) is not bool or type(hold) is not bool:
        reasons.append('invalid-request')
    else:
        if policy_digest!=matrix['policy_digest'] or matrix_digest!=matrix['digest']:
            reasons.append('version-mismatch')
        if claimed_status!='PROPOSED':
            reasons.append('ratification-claim-unverified')
        if not _scope_valid(actor_scope) or not _scope_valid(target_scope):
            reasons.append('invalid-scope')
        elif actor_scope!=target_scope:
            reasons.append('scope-mismatch')
        elif (category,target_scope[0],role,request) not in _RULES:
            reasons.append('no-candidate-rule')
        if request in ('purge-review','compact-review','rotation-review','gc-review','rotate-review'):
            if category in _PROTECTED or protected:
                reasons.append('protected-record')
            if hold:
                reasons.append('hold-present')
    blockers.update(reasons)
    # "review compatible" only means the proposal contains such a rule.
    # Even a compatible review request does not authenticate or authorize.
    return dict(matrix_version=MATRIX_VERSION,policy_status='PROPOSED',
                candidate_review_compatible=not reasons,
                decision='DENY',reasons=sorted(set(reasons)),blockers=sorted(blockers),
                authorized=False,delete_authorized=False,export_authorized=False,
                quota_release_authorized=False)
