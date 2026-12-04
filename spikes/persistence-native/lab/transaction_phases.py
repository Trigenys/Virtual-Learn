"""Validate complete transaction timing traces (microseconds)."""


def transaction_phases(rows, operations, count=28):
    if len(rows) != count or len(operations) != count:
        raise ValueError("incomplete transaction timing")
    result = []
    for i, (row, op) in enumerate(zip(rows, operations), 1):
        if len(row) != 4 or len(op) != 4:
            raise ValueError("invalid transaction timing width")
        index, begin, sql, commit = map(int, row)
        op_index, admission, operation, finish = map(int, op)
        if index != i or op_index != i:
            raise ValueError("out-of-order or duplicate timing")
        if min(begin, sql, commit, admission, operation, finish) < 0:
            raise ValueError("negative timing")
        if begin + sql + commit > operation:
            raise ValueError("transaction timing exceeds callback")
        result.append([begin, sql, commit])
    return result


if __name__ == "__main__":
    import unittest

    class TimingTests(unittest.TestCase):
        def test_valid(self):
            self.assertEqual(transaction_phases([[1, 0, 2, 4]], [[1, 5, 6, 1]], 1), [[0, 2, 4]])

        def test_invalid(self):
            for rows, operations in (
                ([], [[1, 5, 6, 1]]),
                ([[1, 2, 4]], [[1, 5, 6, 1]]),
                ([[2, 0, 2, 4]], [[1, 5, 6, 1]]),
                ([[1, -1, 2, 4]], [[1, 5, 6, 1]]),
                ([[1, 1, 2, 4]], [[1, 5, 6, 1]]),
                ([[1, 0, 2, 4]], [[2, 5, 6, 1]]),
                ([[1, 0, 2, 4], [1, 0, 2, 4]], [[1, 5, 6, 1], [2, 5, 6, 1]]),
            ):
                with self.subTest(rows=rows, operations=operations), self.assertRaises(ValueError):
                    transaction_phases(rows, operations, len(operations))

    unittest.main()
