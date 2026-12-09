import unittest
import index_audit as a


class IndexAudit(unittest.TestCase):
    def test_hygiene_removes_only_redundant_indexes(self):
        before = a.audit('A', hygiene=False)
        after = a.audit('A', hygiene=True)
        self.assertEqual(len(before['explicit_indexes']), 21)
        self.assertEqual({r['index'] for r in before['redundant']}, {'ix_runs_attempt', 'ix_epochs_run'})
        self.assertEqual(set(before['explicit_indexes']) - set(after['explicit_indexes']), {'ix_runs_attempt', 'ix_epochs_run'})
        self.assertEqual(after['redundant'], [])

    def test_profiles_converge_without_findings(self):
        for p in ('A', 'T'):
            with self.subTest(profile=p):
                r = a.audit(p)
                self.assertEqual(r['redundant'], [])
                self.assertEqual(r['missing_parent_keys'], [])
                self.assertEqual(r['trigger_scans'], [])
                self.assertGreater(r['trigger_statements'], 100)
                self.assertEqual(r['catalogue_scans'], {})

    def test_hygiene_is_idempotent_and_teacher_noop(self):
        db = a.build('A', hygiene=True)
        db.executescript((a.ROOT / a.HYGIENE).read_text())
        self.assertEqual(len([i for i in a.inventory(db) if i['origin'] == 'explicit']), 21)
        t0 = {i['index'] for i in a.inventory(a.build('T'))}
        t1 = {i['index'] for i in a.inventory(a.build('T', hygiene=True))}
        self.assertEqual(t1 - t0, {'ix_group_members_student', 'ix_individual_results_member'})
        self.assertEqual(t0 - t1, set())

    def test_unique_fk_parent_key_is_never_redundant(self):
        db = a.build('A')
        self.assertIn(('attempt_grants', ('assignment_id', 'attempt_id')), a.fk_parent_keys(db))
        db.execute('CREATE INDEX ix_attempt_grant_wide ON attempt_grants(assignment_id, attempt_id, grant_id)')
        self.assertNotIn('ux_attempt_grant_scope', {r['index'] for r in a.redundant(db)})

    @staticmethod
    def _mem(sql):
        import sqlite3
        db = sqlite3.connect(':memory:')
        db.executescript(sql)
        return db

    def test_non_unique_copy_of_parent_key_is_redundant(self):
        db = self._mem('CREATE TABLE p(x, y, UNIQUE(x, y)); CREATE TABLE c(x, y, FOREIGN KEY(x, y) REFERENCES p(x, y));'
                       'CREATE INDEX ix_p_xy ON p(x, y);')
        self.assertIn(('p', ('x', 'y')), a.fk_parent_keys(db))
        self.assertEqual([r['index'] for r in a.redundant(db)], ['ix_p_xy'])

    def test_identical_indexes_report_only_one(self):
        db = self._mem('CREATE TABLE t(a, b); CREATE INDEX ix_t_a1 ON t(a, b); CREATE INDEX ix_t_a2 ON t(a, b);')
        self.assertEqual([(r['index'], r['covered_by']) for r in a.redundant(db)], [('ix_t_a2', 'ix_t_a1')])

    def test_expression_indexes_are_not_compared(self):
        db = self._mem('CREATE TABLE t(a, c); CREATE INDEX ix_lower ON t(lower(a)); CREATE INDEX ix_upper ON t(upper(c));')
        self.assertEqual(a.redundant(db), [])

    def test_lookups_still_use_unique_keys_after_hygiene(self):
        db = a.build('A', hygiene=True)
        for sql, idx in (('SELECT run_id FROM simulation_runs WHERE attempt_id=?', 'sqlite_autoindex_simulation_runs'),
                         ('SELECT epoch_id FROM execution_epochs WHERE run_id=?', 'sqlite_autoindex_execution_epochs')):
            plan = ' '.join(r[3] for r in db.execute('EXPLAIN QUERY PLAN ' + sql, (None,)))
            self.assertIn(idx, plan)

    def test_student_results_lookup_is_indexed_only_after_hygiene(self):
        sql = a.LOOKUPS['T']['lookup:student_results_by_student']
        self.assertTrue(a.catalogue_plans(a.build('T'), 'T')['lookup:student_results_by_student'])
        self.assertEqual(a.catalogue_plans(a.build('T', hygiene=True), 'T')['lookup:student_results_by_student'], [])
        plan = ' '.join(r[3] for r in a.build('T', hygiene=True).execute('EXPLAIN QUERY PLAN ' + sql, (None,)))
        self.assertIn('ix_group_members_student', plan)

    def test_unindexed_by_design_is_reported(self):
        r = a.audit('T')
        self.assertEqual(set(r['unindexed_by_design']), set(a.UNINDEXED_BY_DESIGN))


if __name__ == '__main__':
    unittest.main()
