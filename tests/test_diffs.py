import unittest

from codesense.review.diffs import parse, validate_head


class DiffChecks(unittest.TestCase):
    def test_matches_pinned_head(self):
        change = parse("--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-old\n+new")
        validate_head(change, {"a.py": "new\n"})
        with self.assertRaises(ValueError):
            validate_head(change, {"a.py": "other\n"})

    def test_truncated_hunk(self):
        with self.assertRaises(ValueError):
            parse("--- a/a\n+++ b/a\n@@ -2 +2 @@\n-new")

    def test_new_file(self):
        validate_head(
            parse("--- /dev/null\n+++ b/file\n@@ -0,0 +1 @@\n+ok"), {"file": "ok"}
        )
