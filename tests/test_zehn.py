import os
import unittest
from contextlib import nullcontext
from unittest.mock import patch

import httpx

from codesense.integrations import providers, zehn


@patch.dict(os.environ, {"ZEHN_API_KEY": "test-only", "GEMINI_API_KEY": "unused"})
@patch.object(zehn, "service_slot", side_effect=lambda _: nullcontext())
class ZehnTests(unittest.TestCase):
    @patch.object(zehn.httpx, "post", return_value=httpx.Response(200))
    def test_provider_routes(self, post, slot):
        self.assertEqual(providers.embedding_model(), "zehn-embed")
        for path, model in [("embeddings","zehn-embed"), ("chat/completions","glm-5.3-flash"),
                            ("audio/speech","omnivoice"), ("rerank","zehn-rerank")]:
            providers.provider(path, json={"input": "sample"})
            self.assertEqual(post.call_args.args[0], zehn.BASE + path)
            body = post.call_args.kwargs["json"]
            self.assertEqual(body["model"], model)
            if path == "audio/speech":
                self.assertEqual((body["voice"], body["response_format"]), ("default", "mp3"))
        providers.provider("audio/transcriptions", data={}, files={"file": ("clip.wav", b"audio", "audio/wav")})
        self.assertEqual(post.call_args.kwargs["data"], {"model":"zehn-whisper","language":"auto"})

    @patch.object(zehn.httpx, "post", return_value=httpx.Response(429, headers={"Retry-After":"30","X-Request-Id":"ref"},json={"error":{}}))
    def test_rate_limit(self, post, slot):
        with self.assertRaises(zehn.ProviderError) as failure:
            providers.provider("embeddings", json={"input":"sample"})
        self.assertIn("30 seconds", failure.exception.detail)
        self.assertIn("ref", failure.exception.detail)
        post.assert_called_once()
