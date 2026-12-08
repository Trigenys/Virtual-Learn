"""Read-only inventory of actual exchange reference authors for ST-10.

No transport, receipt authentication, purge or payload mutation. Opaque
scientific payloads and external exports remain explicitly unqualified.
"""
import hashlib

import exchange_spike as x
import portable_bundle as portable
from local_cas import StorageError

MAX_AUTHORS=100000
MAX_PAYLOAD_BYTES=64*1024*1024


def scan_authors(db,profile,*,version=9):
    if profile not in ('A','S','T') or not db.in_transaction or db.execute('PRAGMA query_only').fetchone()!=(1,):
        raise StorageError('author scan requires read-only profile snapshot')
    rows=[]
    blockers=set()
    roots=set()
    hints=set()
    total=0
    count=0

    def add(kind,author,release,reference,digest):
        nonlocal count
        count+=1
        if count>MAX_AUTHORS: raise StorageError('GC author scan bound')
        if release is None:
            blockers.add('unresolved-'+kind+'-reference')
        else:
            if type(release) is not bytes or len(release)!=16:
                raise StorageError('invalid author release identity')
            roots.add(release.hex())
        if digest is not None:
            hints.add(digest.hex())
        rows.append(dict(kind=kind,author=author.hex(),release=release.hex() if release is not None else None,
                         reference=reference.hex() if reference is not None else None,
                         pack_digest=digest.hex() if digest is not None else None))

    def linked(sql,kind):
        for author,release,ref,digest in db.execute(sql):
            add(kind,author,release,ref,digest)

    context=" LEFT JOIN session_assignments a ON a.assignment_id=s.assignment_id LEFT JOIN content_references c ON c.reference_id=a.content_reference_id"
    linked("SELECT s.assignment_id,c.release_id,c.reference_id,c.pack_digest FROM session_assignments s LEFT JOIN content_references c ON c.reference_id=s.content_reference_id",'assignment')
    if profile in ('A','S'):
        linked("SELECT s.submission_id,c.release_id,c.reference_id,c.pack_digest FROM submissions s"+context,'submission')
        linked("SELECT o.message_id,c.release_id,c.reference_id,c.pack_digest FROM outbox_messages o JOIN submissions s USING(submission_id)"+context,'outbox')
        linked("SELECT o.receipt_id,c.release_id,c.reference_id,c.pack_digest FROM delivery_receipts o JOIN submissions s USING(submission_id)"+context,'delivery-receipt')
        linked("SELECT e.evidence_id,c.release_id,c.reference_id,c.pack_digest FROM measurement_evidence e LEFT JOIN simulation_runs r ON r.run_id=e.run_id LEFT JOIN run_execution_manifests m ON m.manifest_id=r.execution_manifest_id LEFT JOIN content_references c ON c.reference_id=m.content_reference_id",'scientific-evidence')
    if profile in ('A','T'):
        linked("SELECT s.received_id,c.release_id,c.reference_id,c.pack_digest FROM received_submissions s"+context,'received-submission')
        linked("SELECT o.receipt_id,c.release_id,c.reference_id,c.pack_digest FROM acceptance_receipts o JOIN received_submissions s USING(received_id)"+context,'acceptance-receipt')
        linked("SELECT o.message_id,c.release_id,c.reference_id,c.pack_digest FROM inbox_messages o JOIN received_submissions s ON s.received_id=o.outcome_ref"+context,'inbox')
    if profile=='T' and version>=6:
        linked("SELECT e.evidence_id,c.release_id,c.reference_id,c.pack_digest FROM received_evidence e JOIN received_submissions s USING(received_id)"+context,'received-evidence')
    if profile=='T' and version>=5:
        linked("SELECT p.publication_id,c.release_id,c.reference_id,c.pack_digest FROM grade_publications p JOIN individual_results i USING(result_id) JOIN evaluation_revisions v USING(evaluation_revision_id) JOIN evaluations e USING(evaluation_id) JOIN received_submissions s USING(received_id)"+context,'grade-publication')

    def check_bundle(kind,author,assignment,submission,grant,attempt,recipient,sender,version,n,raw,digest,revision=None):
        nonlocal total
        if raw is None or n is None:
            blockers.add('missing-'+kind)
            return
        total+=n
        if total>MAX_PAYLOAD_BYTES:
            raise StorageError('GC bundle byte bound')
        try:
            if type(n) is not int or n!=len(raw) or not 0<n<=x.MAX_BYTES:
                raise x.Conflict('stored byte length mismatch')
            # Existing parser only consumes sender/recipient/raw/digest;
            # dummy message/stream are unused by parse, not a transport claim.
            e=x.Envelope(sender,recipient,b'',b'',0,raw,digest)
            ids,obj,_=(portable.parse if version==2 else x.parsed)(e)
            expected=dict(assignment=assignment,submission=submission,grant=grant,
                          attempt=attempt,recipient=recipient,sender=sender)
            if revision is not None: expected['revision']=revision
            if any(ids[k]!=v for k,v in expected.items()):
                raise x.Conflict('stored ledger mismatch')
            if version==2 and obj['content']!=portable.content(db,assignment):
                raise x.Conflict('stored content mismatch')
            if version==2:
                hints.add(obj['content']['pack_digest'])
            else:
                blockers.add('legacy-bundle-external-replay-unqualified')
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
            blockers.add('invalid-'+kind)
        # Exact byte identity contributes to freshness, not authenticity.
        rows.append(dict(kind=kind,author=author.hex(),version=version,
                         stored_digest=digest.hex(),observed_digest=hashlib.sha256(raw).hexdigest()))

    if profile in ('A','S'):
        sql="""SELECT s.submission_id,s.assignment_id,s.submission_id,s.grant_id,s.attempt_id,s.recipient_scope_id,
          g.authorized_owner,b.schema_version,b.byte_size,b.exact_payload,s.bundle_digest,s.report_revision_id
          FROM submissions s LEFT JOIN submission_bundles b USING(submission_id)
          LEFT JOIN attempt_grants g ON g.attempt_id=s.attempt_id AND g.assignment_id=s.assignment_id"""
        for row in db.execute(sql):
            check_bundle('submission-bundle',*row)
    if profile in ('A','T'):
        sql="""SELECT s.received_id,s.assignment_id,s.submission_id,s.grant_id,s.remote_attempt_id,s.recipient_scope_id,
          g.authorized_owner,s.schema_version,b.byte_size,b.exact_payload,s.digest
          FROM received_submissions s LEFT JOIN received_bundles b USING(received_id)
          LEFT JOIN attempt_grants g ON g.attempt_id=s.remote_attempt_id AND g.assignment_id=s.assignment_id"""
        for row in db.execute(sql):
            check_bundle('received-bundle',*row)
    blockers.add('opaque-scientific-payload-and-external-export-unqualified')
    return dict(roots=sorted(roots),authors=sorted(rows,key=lambda a:(a['kind'],a['author'],str(a))),
                pack_digest_hints=sorted(hints),blockers=sorted(blockers),
                inspected_payload_bytes=total)
