import math
import unittest

from evaluate import ndcg_at, precision_at, violations_at


class MetricTests(unittest.TestCase):
    def test_precision_counts_grade_two_and_three_and_empty_slots_as_misses(self):
        self.assertEqual(precision_at([3, 2, 1, 0]), 2 / 5)
        self.assertEqual(violations_at([3, 0, 1, 0]), 2 / 5)

    def test_ndcg_gives_grade_one_no_gain(self):
        self.assertEqual(ndcg_at([3, 2], [2, 3, 1, 0]), 1.0)
        self.assertAlmostEqual(ndcg_at([1, 3], [3, 1]), (3 / math.log2(3)) / 3)
        self.assertIsNone(ndcg_at([1], [1, 0]))
