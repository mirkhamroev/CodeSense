import os
import unittest
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/test")
from fastapi import HTTPException
from codesense.api.routes.github_login import config, github_identity, Exchange
from codesense.api.routes.repositories import github_repository


class GitHubAccess(unittest.TestCase):
    def test_paste_repository(self):
        expected = "mirkhamroev/mediflow-erp"
        for value in (
            expected,
            "https://github.com/" + expected + "/",
            "https://github.com/" + expected + ".git",
        ):
            self.assertEqual(github_repository(value), expected)

    def test_reject_non_repository(self):
        for value in (
            "https://other.example/a/b",
            "https://github.com/a/b/pull/5",
            "../demo",
        ):
            with self.assertRaises(HTTPException):
                github_repository(value)

    @patch("codesense.api.routes.github_login.settings", return_value={"client_id":"","client_secret":"","redirect_uri":"http://localhost/callback"})
    def test_optional_login(self, settings):
        self.assertFalse(config()["enabled"])

    @patch("codesense.api.routes.github_login.settings", return_value={"client_id":"test","client_secret":"fixture","redirect_uri":"http://localhost/callback"})
    @patch("codesense.api.routes.github_login.httpx.Client")
    def test_verified_primary_email(self, client, settings):
        upstream = client.return_value.__enter__.return_value
        upstream.post.return_value.json.return_value = {"access_token": "fixture"}
        upstream.get.return_value.raise_for_status.return_value.json.side_effect = [
            {"id": 42},
            [{"email": "user@example.test", "primary": True, "verified": False}],
        ]
        with self.assertRaises(HTTPException) as error:
            github_identity(Exchange(code="test", verifier="a" * 43))
        self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(
            upstream.post.call_args.kwargs["data"]["code_verifier"], "a" * 43
        )
