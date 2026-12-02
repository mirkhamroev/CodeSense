import os
import unittest
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/test")
from fastapi import HTTPException
from codesense.integrations import providers as runtime


class Providers(unittest.TestCase):
    def test_missing_key(self):
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": ""}),
            self.assertRaises(HTTPException) as exc,
        ):
            runtime.provider("embeddings")
        self.assertEqual(exc.exception.status_code, 503)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "unit-test"})
    @patch("codesense.integrations.providers.httpx.post")
    def test_grounded_chat(self, post):
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": "See a.py:2"}}]
        }
        self.assertEqual(
            runtime.answer("Where?", {"path": "a.py", "line": 2}), "See a.py:2"
        )
        self.assertIn("a.py", post.call_args.kwargs["json"]["messages"][1]["content"])
