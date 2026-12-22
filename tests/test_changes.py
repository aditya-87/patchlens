import unittest

from lens.changes import added_lines, review


class ChangeTests(unittest.TestCase):
    def test_two_hunks(self):
        patch = "@@ -3,2 +3,3 @@\n same\n-old\n+new\n+next\n@@ -8 +9 @@\n-xx\n+yy"
        self.assertEqual(added_lines(patch), {4, 5, 9})

    def test_only_changed(self):
        report = review("x = 1/0\ny = val == None", before="x = 1/0")
        self.assertEqual(report["filtered"], 1)
        self.assertEqual(report["findings"][0]["line"], 2)

    def test_delete(self):
        self.assertEqual(added_lines("@@ -1 +0,0 @@\n-x"), set())

    def test_no_changes(self):
        self.assertEqual(review("x=1/0", before="x=1/0")["findings"], [])

    def test_multiline(self):
        result = review("def x(a=[\n 3\n]): pass", changed={2})
        self.assertEqual(result["findings"][0]["line"], 2)

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            added_lines("missing patch")

    def test_addition_starting_with_plus(self):
        self.assertEqual(added_lines("@@ -0,0 +1 @@\n+++value"), {1})
