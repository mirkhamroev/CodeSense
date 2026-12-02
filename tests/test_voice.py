import os
import unittest
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL","postgresql+psycopg://localhost/test")

from fastapi.testclient import TestClient
from codesense.services.voice import app


class LiveVoice(unittest.TestCase):
    @patch("codesense.services.voice.provider")
    @patch("codesense.services.voice.discuss",return_value="The test failed on line 4.")
    @patch("codesense.services.voice.job",return_value={"result":{"line":4}})
    @patch("codesense.services.voice.owner",return_value=uuid4())
    def test_audio_turn(self,owner,job,answer,provider):
        provider.return_value.json.return_value={"text":"Which line?"}
        provider.return_value.content=b"spoken answer"
        with TestClient(app).websocket_connect(f"/reviews/{uuid4()}/live") as socket:
            socket.send_text("session")
            socket.send_bytes(b"recording")
            self.assertEqual(socket.receive_json()["transcript"],"Which line?")
            self.assertEqual(socket.receive_bytes(),b"spoken answer")
        self.assertEqual(provider.call_count,2)


class EditableVoice(unittest.TestCase):
    def setUp(self):
        from codesense.api.dependencies import workspace
        app.dependency_overrides[workspace] = lambda: uuid4()
        self.addCleanup(app.dependency_overrides.pop, workspace)
        self.client = TestClient(app)

    @patch("codesense.services.voice.discuss")
    @patch("codesense.services.voice.provider")
    def test_transcription_is_only_a_draft(self, provider, discuss):
        provider.return_value.json.return_value = {"text": "Which tests past?"}
        response = self.client.post("/transcriptions", files={"file": ("clip.webm", b"audio", "audio/webm")})
        self.assertEqual(response.json(), {"transcript": "Which tests past?"})
        discuss.assert_not_called()
        self.assertEqual(provider.call_count, 1)

    @patch("codesense.services.voice.job")
    @patch("codesense.services.voice.discuss", return_value="All tests passed.")
    def test_submit_uses_edited_question(self, discuss, job):
        review = uuid4()
        response = self.client.post(f"/reviews/{review}/discussion", json={"text": "Which tests passed?"})
        self.assertEqual(response.json(), {"answer": "All tests passed."})
        self.assertEqual(discuss.call_args.args[:2], ("Which tests passed?", job.return_value))
        self.assertEqual(job.call_args.args[0], review)

    @patch("codesense.services.voice.provider")
    def test_blank_transcript_reports_no_speech(self, provider):
        provider.return_value.json.return_value = {"text": "  "}
        response = self.client.post("/transcriptions", files={"file": ("short.ogg", b"audio", "audio/ogg")})
        self.assertEqual(response.status_code, 422)
        self.assertIn("No speech recognized", response.json()["detail"])
