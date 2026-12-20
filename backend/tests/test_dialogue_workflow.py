import base64
import csv
import io
import json
import os
import unittest
import wave
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from calls import Prediction
from main import app


def recording():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(3200))
    return buffer.getvalue()


@unittest.skipUnless(os.getenv("ANTISCAM_TEST_DATABASE_URL"), "requires a disposable migrated database")
class DialogueWorkflow(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {
            "DATABASE_URL": os.environ["ANTISCAM_TEST_DATABASE_URL"],
            "OPENAI_API_KEY": "",
        })
        self.addCleanup(environment.stop)
        environment.start()
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        if os.getenv("APP_SHARED_PASSWORD"):
            self.assertEqual(self.client.get("/api/calls").status_code, 401)
            self.assertEqual(self.client.post("/api/session", json={"password": "wrong"}).status_code, 401)
            self.assertEqual(self.client.post(
                "/api/session", json={"password": os.environ["APP_SHARED_PASSWORD"]},
            ).status_code, 200)

    def test_dialogue_review_and_export(self):
        for language, phrase in {
            "kk": "Сәлеметсіз бе!",
            "ru": "Добрый день!",
            "en": "Good afternoon!",
        }.items():
            with self.subTest(language=language):
                self.check_workflow(language, phrase)

    def check_workflow(self, language, phrase):
        wav = recording()
        recognition = patch("main.recognize", return_value=phrase)
        speech = patch("main.synthesize", return_value=(base64.b64encode(wav).decode(), 0.1))
        with recognition, speech:
            self.check_persistence(language, phrase, wav)

    def check_persistence(self, language, phrase, wav):
        payload = {"id": str(uuid4()), "language": language, "intended_class": "legitimate", "researcher": "Test"}
        response = self.client.post("/api/calls", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        path = f"/api/calls/{payload['id']}"
        self.assertEqual(self.client.put(f"{path}/finish").status_code, 409)
        self.assertEqual(self.client.post(f"{path}/voice-turn", content=wav).status_code, 415)
        headers = {"Content-Type": "audio/wav"}
        first_id = str(uuid4())
        first = self.client.post(f"{path}/voice-turn", params={"turn_id": first_id, "expected_turn": 0},
                                 content=wav, headers=headers)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertTrue(first.json()["reply_audio_base64"])
        replay = self.client.post(f"{path}/voice-turn", params={"turn_id": first_id, "expected_turn": 0},
                                  content=wav, headers=headers)
        self.assertEqual(replay.json()["turn"], first.json()["turn"])
        self.assertEqual(self.client.post(f"{path}/voice-turn", params={"expected_turn": 0},
                                          content=wav, headers=headers).status_code, 409)
        self.assertEqual(self.client.post(f"{path}/voice-turn", params={"expected_turn": -1},
                                          content=wav, headers=headers).status_code, 422)
        second = self.client.post(f"{path}/voice-turn", params={"expected_turn": 1}, content=wav, headers=headers)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertNotEqual(first.json()["reply"], second.json()["reply"])
        active = self.client.get(path).json()
        self.assertEqual(active["status"], "active")
        self.assertEqual([turn["position"] for turn in active["turns"]], [0, 1])

        finished = self.client.put(f"{path}/finish").json()
        self.assertEqual(finished["status"], "finished")
        self.assertEqual(self.client.put(f"{path}/finish").json()["ended_at"], finished["ended_at"])
        self.assertEqual(self.client.post(f"{path}/voice-turn", content=wav, headers=headers).status_code, 409)

        review = {
            "confirmed_class": "unclear",
            "reviewer": "Reviewer",
            "turns": [
                {"id": turn["id"], "transcript": f"={phrase}", "reply": turn["reply"]}
                for turn in finished["turns"]
            ],
        }
        reviewed = self.client.put(f"{path}/review", json=review)
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        self.assertEqual(reviewed.json()["status"], "reviewed")
        self.assertEqual(self.client.put(f"{path}/review", json=review).json(), reviewed.json())
        self.assertEqual(self.client.put(f"{path}/review", json={**review, "confirmed_class": "fraud"}).status_code, 409)

        prediction = Prediction(label="legitimate", model="fixture-model", created_at=datetime.now(timezone.utc))
        with patch("main.assess_call", return_value=prediction):
            self.assertEqual(self.client.post(f"{path}/assessment").status_code, 200)
        stored = self.client.get(path).json()
        self.assertEqual(stored["prediction"]["label"], "legitimate")
        self.assertEqual(stored["confirmed_class"], "unclear")
        self.assertEqual(stored["turns"][0]["transcript"], phrase)
        self.assertEqual(stored["turns"][0]["corrected_transcript"], f"={phrase}")

        exported_json = self.client.get("/api/calls/export/jsonl")
        self.assertEqual(exported_json.status_code, 200, exported_json.text)
        self.assertIn(stored, [json.loads(line) for line in exported_json.text.splitlines()])
        self.assertNotIn("reply_audio_base64", exported_json.text)
        exported_csv = self.client.get("/api/calls/export/csv")
        self.assertEqual(exported_csv.status_code, 200, exported_csv.text)
        rows = [row for row in csv.DictReader(io.StringIO(exported_csv.text)) if row["call_id"] == payload["id"]]
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["reviewed_text"], f"'={phrase}")
