"""DB-05 index audit for the experimental SQLite spike (stdlib only).

Builds clean A/T profile schemas, inventories explicit and automatic indexes,
detects redundant explicit indexes, lists foreign-key parent keys that must stay
indexed, and checks EXPLAIN QUERY PLAN for trigger bodies, views and the
representative read/write catalogue. Read-only on the files; databases are in memory.
"""
from pathlib import Path
import json
import re
import sqlite3
import sys
import profile_schema
import read_queries

ROOT = Path(__file__).parent
EXTRA = ('008_evaluation.sql', '009_session_control.sql', '010_scientific_journal.sql', '011_interop.sql',
         '012_received_evidence.sql', '013_asset_registry.sql', '014_pack_lifecycle.sql')
HYGIENE = '015_index_hygiene.sql'

# Representative write-path and lookup statements taken from the spike modules
# (exchange_spike, portable_bundle, pack_lifecycle, local_cas). Profile A = student post, T = teacher post.
WRITE_PATH = {
    'A': {
        'report_evidence_by_revision': 'SELECT evidence_id,purpose FROM report_evidence WHERE report_revision_id=? ORDER BY ordinal',
        'outbox_due': "SELECT message_id,next_attempt_at FROM outbox_messages WHERE state='pending' AND next_attempt_at<=? ORDER BY next_attempt_at,message_id LIMIT 10",
        'outbox_by_submission': 'SELECT o.sender_scope,o.recipient_scope,o.message_id,o.stream_id,o.seq,b.exact_payload,s.bundle_digest FROM outbox_messages o JOIN submission_bundles b USING(submission_id) JOIN submissions s USING(submission_id) WHERE o.submission_id=?',
        'checkpoint_latest': read_queries.QUERIES['latest_checkpoint'],
        'evidence_by_attempt': 'SELECT count(*) FROM measurement_evidence WHERE attempt_id=?',
        'runs_by_attempt': 'SELECT run_id FROM simulation_runs WHERE attempt_id=?',
        'epochs_by_run': 'SELECT epoch_id FROM execution_epochs WHERE run_id=?',
        'installed_pack_active': "SELECT installation_pack_id FROM installed_packs WHERE pack_code=? AND platform=? AND state='active'",
        'release_by_manifest': 'SELECT release_id FROM content_releases WHERE manifest_digest=?',
        'installed_by_manifest': 'SELECT r.release_id,p.exact_manifest FROM content_releases r JOIN pack_manifests p USING(release_id) JOIN installed_packs i USING(release_id) WHERE r.manifest_digest=?',
        'group_members_ordered': 'SELECT member_id FROM session_group_members WHERE group_id=? ORDER BY ordinal',
    },
    'T': {
        'received_by_submission_or_grant': 'SELECT received_id FROM received_submissions WHERE recipient_scope_id=? AND (submission_id=? OR grant_id=?)',
        'inbox_dedup': 'SELECT message_id FROM inbox_messages WHERE receiver_scope=? AND sender_scope=? AND stream_id=? AND seq=?',
        'pending_review_page': 'SELECT received_id FROM vw_received_pending_review WHERE recipient_scope_id=? ORDER BY received_at,received_id LIMIT 50',
        'evidence_of_received': 'SELECT count(*) FROM received_evidence WHERE received_id=?',
        'participants_of_received': 'SELECT * FROM received_participants WHERE received_id=?',
        'enrollments_of_class': 'SELECT student_id FROM vw_current_student_enrollments WHERE classroom_id=?',
        'installed_pack_active': "SELECT installation_pack_id FROM installed_packs WHERE pack_code=? AND platform=? AND state='active'",
        'release_by_manifest': 'SELECT release_id FROM content_releases WHERE manifest_digest=?',
        'installed_by_manifest': 'SELECT r.release_id,p.exact_manifest FROM content_releases r JOIN pack_manifests p USING(release_id) JOIN installed_packs i USING(release_id) WHERE r.manifest_digest=?',
        'group_members_ordered': 'SELECT member_id FROM session_group_members WHERE group_id=? ORDER BY ordinal',
    },
}
# Views read through a key on the dashboard / review paths: view -> key column.
VIEW_KEYS = {
    'A': {'vw_attempt_summary': 'attempt_id', 'vw_latest_checkpoints': 'run_id', 'vw_active_simulation_runs': 'attempt_id',
          'vw_latest_frozen_reports': 'attempt_id'},
    'T': {'vw_received_pending_review': 'recipient_scope_id', 'vw_selection_head': 'assignment_id',
          'vw_result_decision_head': 'result_id', 'official_submission_selections': 'assignment_id', 'vw_latest_finalized_evaluations': 'evaluation_id',
          'vw_official_student_results': 'assignment_id', 'vw_received_evidence': 'received_id',
          'vw_assignment_scope': 'assignment_id', 'vw_current_student_enrollments': 'classroom_id'},
}


def build(profile, extra=EXTRA, hygiene=False, path=':memory:'):
    db = sqlite3.connect(path, isolation_level=None)
    profile_schema.install(db, profile)
    for name in extra + ((HYGIENE,) if hygiene else ()):
        db.executescript((ROOT / name).read_text())
    return db


def inventory(db):
    rows = []
    for (table,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        for _, name, unique, origin, partial in db.execute(f'PRAGMA index_list("{table}")'):
            cols = tuple(r[2] for r in db.execute(f'PRAGMA index_info("{name}")'))
            rows.append({'table': table, 'index': name, 'columns': cols, 'unique': bool(unique),
                         'partial': bool(partial), 'origin': {'c': 'explicit', 'u': 'unique', 'pk': 'pk'}[origin]})
    return rows


def _tables(db):
    return {n for (n,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def _primary_key(db, table):
    return tuple(r[1] for r in sorted((r for r in db.execute(f'PRAGMA table_info("{table}")') if r[5]), key=lambda r: r[5]))


def fk_parent_keys(db):
    """(parent_table, parent_columns) referenced by a foreign key whose parent table exists in this profile.
    A parent column of NULL means the parent's PRIMARY KEY. The parent side needs a unique index."""
    keys, tables = set(), _tables(db)
    for table in tables:
        groups = {}
        for fk_id, _, parent, child_col, parent_col, *_ in db.execute(f'PRAGMA foreign_key_list("{table}")'):
            groups.setdefault((fk_id, parent), []).append(parent_col)
        for (_, parent), cols in groups.items():
            if parent not in tables:
                continue
            keys.add((parent, _primary_key(db, parent) if None in cols else tuple(cols)))
    return keys


def absent_fk_parents(db):
    """FKs whose parent table is not installed in this profile (composition finding, not an index finding)."""
    out, tables = set(), _tables(db)
    for table in tables:
        for row in db.execute(f'PRAGMA foreign_key_list("{table}")'):
            if row[2] not in tables:
                out.add((table, row[2]))
    return sorted(out)


def fk_children(db):
    out = []
    for (table,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        groups = {}
        for fk_id, _, parent, child_col, *_ in db.execute(f'PRAGMA foreign_key_list("{table}")'):
            groups.setdefault((fk_id, parent), []).append(child_col)
        for (_, parent), cols in groups.items():
            out.append((table, tuple(cols), parent))
    return out


def _covers_prefix(index_cols, cols):
    return tuple(index_cols[:len(cols)]) == tuple(cols)


def _candidate(i):
    return i['origin'] == 'explicit' and not i['unique'] and not i['partial'] and None not in i['columns']


def redundant(db):
    """Explicit, non-unique, non-partial column indexes whose columns are a leading prefix of another
    non-partial index on the same table. A non-unique index can never back a foreign-key parent key, so
    no exemption is needed for it. Of identical candidates, the first by name is kept and the others are
    reported. Expression indexes (a column of NULL in index_info) are never compared."""
    inv = inventory(db)
    found = []
    for a in inv:
        if not _candidate(a):
            continue
        for b in inv:
            if b is a or b['table'] != a['table'] or b['partial'] or len(b['columns']) < len(a['columns']):
                continue
            if b['columns'] == a['columns'] and _candidate(b) and b['index'] > a['index']:
                continue
            if _covers_prefix(b['columns'], a['columns']):
                found.append({'index': a['index'], 'table': a['table'], 'columns': a['columns'], 'covered_by': b['index']})
                break
    return found


def unindexed_fk_children(db):
    """Child-side FK columns with no index starting with them (informational: costs parent DELETE/UPDATE)."""
    inv = inventory(db)
    out = []
    for table, cols, parent in fk_children(db):
        if not any(i['table'] == table and not i['partial'] and _covers_prefix(i['columns'], cols) for i in inv):
            out.append({'table': table, 'columns': cols, 'parent': parent})
    return out


def missing_parent_keys(db):
    """FK parent keys without a full unique index on exactly those columns (must be empty)."""
    inv = inventory(db)
    miss = []
    for parent, cols in sorted(fk_parent_keys(db)):
        if not any(i['table'] == parent and i['unique'] and not i['partial'] and set(i['columns']) == set(cols) for i in inv):
            if set(_primary_key(db, parent)) != set(cols):
                miss.append({'table': parent, 'columns': cols})
    return miss


def _scan_lines(db, sql, params=None):
    if params is None:
        params = {k: None for k in re.findall(r':(\w+)', sql)} or [None] * sql.count('?')
    plan = db.execute('EXPLAIN QUERY PLAN ' + sql, params).fetchall()
    return [p[3] for p in plan if p[3].startswith('SCAN') and 'CONSTANT' not in p[3]]


def trigger_plans(db):
    """Every statement in every trigger body, with NEW/OLD bound as parameters."""
    checked, scans = 0, []
    for name, sql in db.execute("SELECT name,sql FROM sqlite_schema WHERE type='trigger'"):
        m = re.search(r'\bBEGIN\b(.*)\bEND\s*;?\s*$', sql, re.S | re.I)
        text = re.sub(r'RAISE\s*\([^)]*\)', 'NULL', m[1])
        text = re.sub(r'\b(NEW|OLD)\.(\w+)', r':\1_\2', text)
        pending = ''
        for part in text.split(';'):
            pending += part + ';'
            if not sqlite3.complete_statement(pending):
                continue
            stmt, pending = pending.strip().rstrip(';').strip(), ''
            if not stmt:
                continue
            checked += 1
            for line in _scan_lines(db, stmt):
                scans.append({'trigger': name, 'plan': line, 'sql': stmt[:160]})
    return checked, scans


def catalogue_plans(db, profile):
    """Representative reads (read_queries for A), keyed view reads and write-path lookups."""
    queries = {}
    if profile == 'A':
        queries.update({'read:' + k: v for k, v in read_queries.QUERIES.items()})
    for view, key in VIEW_KEYS[profile].items():
        queries['view:' + view] = f'SELECT * FROM {view} WHERE {key}=?'
    queries.update({'write:' + k: v for k, v in WRITE_PATH[profile].items()})
    queries.update(LOOKUPS.get(profile, {}))
    out = {}
    for name, sql in queries.items():
        out[name] = _scan_lines(db, sql)
    return out


# Scans accepted on purpose, with the reason (reviewed in the DB-05 report).
ACCEPTED_SCANS = {
    'read:epoch_lineage': 'scans of the recursive CTE working set, bounded to 65 rows; each step uses the epoch PK',
    'read:reading_history': 'scans of the materialized CTE bounded to 1001 rows; the base table is reached by index',
}
# Lookups promoted to the gated catalogue once DT-05 measured them (indexed by 015).
LOOKUPS = {
    'T': {'lookup:student_results_by_student': 'SELECT * FROM vw_official_student_results WHERE student_id=?'},
}
# Lookups that are NOT indexed and are kept out of the gated catalogue on purpose; load_bench (DT-05)
# measures them on a realistic history (9.4 ms p95 after 5 years for this one, so no index yet).
UNINDEXED_BY_DESIGN = {
    'selection_head_by_received': 'SELECT * FROM vw_selection_head WHERE received_id=?',
}


def audit(profile, hygiene=True):
    db = build(profile, hygiene=hygiene)
    inv = inventory(db)
    checked, tscans = trigger_plans(db)
    plans = catalogue_plans(db, profile)
    report = {
        'profile': profile, 'sqlite': sqlite3.sqlite_version, 'hygiene': hygiene,
        'explicit_indexes': sorted(i['index'] for i in inv if i['origin'] == 'explicit'),
        'automatic_indexes': sum(1 for i in inv if i['origin'] != 'explicit'),
        'redundant': redundant(db),
        'missing_parent_keys': missing_parent_keys(db),
        'absent_fk_parents': absent_fk_parents(db),
        'unindexed_by_design': {k: _scan_lines(db, v) for k, v in UNINDEXED_BY_DESIGN.items()} if profile == 'T' else {},
        'unindexed_fk_children': unindexed_fk_children(db),
        'trigger_statements': checked, 'trigger_scans': tscans,
        'catalogue': {k: v for k, v in plans.items()},
        'catalogue_scans': {k: v for k, v in plans.items() if v and k not in ACCEPTED_SCANS},
    }
    db.close()
    return report


def main(argv):
    hygiene = '--before' not in argv
    out = [audit(p, hygiene) for p in ('A', 'T')]
    print(json.dumps(out, indent=1, default=list))
    bad = any(r['redundant'] or r['missing_parent_keys'] or r['trigger_scans'] or r['catalogue_scans'] for r in out)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
