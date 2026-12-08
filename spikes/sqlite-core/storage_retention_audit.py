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
