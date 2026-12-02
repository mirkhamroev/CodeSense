import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/test")

from codesense.api.routes.reviews import file_diff, review_files


class LargePullRequest(unittest.TestCase):
    def test_partial_patch_is_unavailable(self):
        file = dict(filename="demo.py", status="added", additions=2, deletions=0,
                    patch="@@ -0,0 +1 @@\n+first")
        self.assertIsNone(file_diff(file))

    @patch("codesense.api.routes.reviews.enqueue_review")
    @patch("codesense.api.routes.reviews.source_files", return_value={"empty.py": "", "demo.py": "hello\n"})
    def test_counts_only_validated_patches(self, source_files, enqueue):
        pr = {"changed_files": 3, "head": {"sha": "a"}, "base": {"sha": "b"}}
        files = [
            dict(filename="demo.py", status="added", changes=1, additions=1, deletions=0,
                 patch="@@ -0,0 +1 @@\n+hello"),
            dict(filename="empty.py", status="added", changes=0),
            dict(filename="binary.bin", status="added", changes=0),
        ]
        client = Mock()
        client.get.side_effect = [Mock(status_code=200, json=lambda: files), Mock(status_code=200, json=lambda: pr)]
        review_files(client, "https://example.invalid/pulls/1", pr, {"id": "snapshot"}, None, None)
        payload = enqueue.call_args.args[0]
        self.assertEqual(payload["coverage"], {"total": 3, "reviewed": 1, "empty": 1, "omitted": ["binary.bin"]})
        self.assertIn("+++ b/demo.py", payload["diff"])
