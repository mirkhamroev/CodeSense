import os
import unittest
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/test")
from codesense.review.diffs import apply_patch
from codesense.indexing.chunks import chunks
from codesense.review.workflow import review_graph


class WorkflowTests(unittest.TestCase):
    def test_classes_and_functions_have_line_anchors(self):
        items = list(
            chunks(
                {"app.py": "import os\nclass Demo:\n    def run(self):\n        pass"}
            )
        )
        self.assertEqual([v["line"] for v in items], [1, 2, 3])

    def test_patch_conflict(self):
        with self.assertRaises(ValueError):
            apply_patch(
                "--- a/a\n+++ b/a\n@@ -1 +1 @@\n-wrong\n+correct", {"a": "different\n"}
            )

    def test_clean_graph(self):
        with (
            patch("codesense.review.workflow.engine") as db,
            patch("codesense.review.workflow.indexed_entries", return_value=[]),
            patch("codesense.review.workflow.httpx.post") as sandbox,
            patch.dict(os.environ, {"OPENAI_API_KEY": ""}),
        ):
            db.connect.return_value.__enter__.return_value.scalar.return_value = None
            sandbox.return_value.json.return_value = {
                "syntax_findings": [],
                "tests": {"status": "passed", "log": "OK"},
            }
            result = review_graph(
                uuid4(),
                {"diff": "sample", "repository": str(uuid4())},
                {"result": {"key": "test"}},
                {},
            )
            self.assertEqual(result["tests"]["status"], "passed")
            self.assertEqual(sandbox.call_count, 1)
