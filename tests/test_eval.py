from unittest import TestCase
from lens.evaluate import score


class ScoreTests(TestCase):
    def test_true_positive(self):
        self.assertEqual(score([{"source": "a = 2/0", "expected": ["PL103"]}])["tp"], 1)

    def test_wrong_category(self):
        result = score([{"source": "a = 2/0", "expected": ["PL104"]}])
        self.assertEqual((result["fp"], result["fn"]), (1, 1))

    def test_repeated_code(self):
        self.assertEqual(score([{"source": "a=1/0\nb=1/0", "expected": ["PL103"]}])["fp"], 1)
