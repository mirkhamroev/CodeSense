import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException

from codesense.integrations import gemini


class GeminiProvider(unittest.TestCase):
    @patch("codesense.integrations.gemini.call")
    def test_embedding_batch_uses_requested_dimensions(self, call):
        call.return_value = {"embeddings": [{"values": [1.] * 1536}, {"values": [2.] * 1536}]}
        rows = gemini.provider("embeddings", json={"input": ["one", "two"]}).json()["data"]
        requests = call.call_args.args[2]["requests"]
        self.assertEqual([r["outputDimensionality"] for r in requests], [1536, 1536])
        self.assertEqual([row["embedding"][0] for row in rows], [1., 2.])

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test"})
    @patch("codesense.integrations.gemini.httpx.post")
    def test_quota_error_does_not_retry(self, post):
        post.return_value = Mock(status_code=429)
        with self.assertRaises(HTTPException) as caught:
            gemini.call(gemini.FLASH, "generateContent", {})
        self.assertEqual(caught.exception.status_code, 429)
        post.assert_called_once()
