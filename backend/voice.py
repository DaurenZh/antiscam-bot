import base64
import io
import json
import logging
import os
import re
import wave
from http.client import HTTPException as HTTPClientError
from typing import Literal
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

from fastapi import HTTPException
from pydantic import BaseModel

Language = Literal["kk", "ru", "en"]

SAMPLE_RATE = 16_000
MAX_SECONDS = 12
MAX_AUDIO_BYTES = SAMPLE_RATE * MAX_SECONDS * 2 + 1024

# The research bot responds as the recipient of a simulated call.
VOICES = {
    "kk": (
        "kk-KZ",
        "kk-KZ-AigulNeural",
        "Түсінікті. Не болғанын нақтылап айта аласыз ба?",
    ),
    "ru": (
        "ru-RU",
        "ru-RU-SvetlanaNeural",
        "Понятно. Вы можете уточнить, что произошло?",
    ),
    "en": (
        "en-US",
        "en-US-JennyNeural",
        "I see. Could you tell me a little more about what happened?",
    ),
}

logger = logging.getLogger(__name__)


class VoiceTurn(BaseModel):
    transcript: str
    reply: str
    reply_audio_base64: str


def validate_audio(audio: bytes) -> None:
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            valid = (
                wav.getnchannels() == 1
                and wav.getsampwidth() == 2
                and wav.getframerate() == SAMPLE_RATE
                and 0 < wav.getnframes() <= SAMPLE_RATE * MAX_SECONDS
                and len(wav.readframes(wav.getnframes())) == wav.getnframes() * 2
            )
    except (EOFError, wave.Error):
        valid = False
    if not valid:
        raise HTTPException(status_code=422, detail="invalid_audio")


def azure_post(url: str, body: bytes, headers: dict[str, str]) -> bytes:
    try:
        with urlopen(Request(url, data=body, headers=headers, method="POST"), timeout=12) as response:
            return response.read(1_000_001)
    except (OSError, HTTPClientError) as error:
        logger.warning("Azure Speech request failed (%s)", type(error).__name__)
        raise HTTPException(status_code=502, detail="speech_unavailable") from error


def create_voice_turn(language: Language, audio: bytes) -> VoiceTurn:
    key = os.getenv("AZURE_SPEECH_KEY", "").strip()
    resource = os.getenv("AZURE_SPEECH_RESOURCE", "").strip().lower()
    region = os.getenv("AZURE_SPEECH_REGION", "").strip().lower()
    if not key or not re.fullmatch(r"[a-z0-9-]+", resource) or not re.fullmatch(r"[a-z0-9-]+", region):
        raise HTTPException(status_code=503, detail="speech_not_configured")

    locale, voice, reply = VOICES[language]
    auth = {"Ocp-Apim-Subscription-Key": key}
    query = urlencode({"language": locale, "format": "simple"})
    recognition = azure_post(
        f"https://{resource}.cognitiveservices.azure.com"
        f"/stt/speech/recognition/conversation/cognitiveservices/v1?{query}",
        audio,
        {**auth, "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000", "Accept": "application/json"},
    )
    try:
        result = json.loads(recognition)
    except (UnicodeError, ValueError) as error:
        raise HTTPException(status_code=502, detail="speech_unavailable") from error
    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail="speech_unavailable")

    status = result.get("RecognitionStatus")
    if status in ("NoMatch", "InitialSilenceTimeout", "BabbleTimeout"):
        raise HTTPException(status_code=422, detail="no_speech")

    transcript = result.get("DisplayText")
    if status != "Success" or not isinstance(transcript, str):
        raise HTTPException(status_code=502, detail="speech_unavailable")
    if not transcript.strip():
        raise HTTPException(status_code=422, detail="no_speech")

    ssml = (
        f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{locale}">'
        f'<voice name="{voice}">{escape(reply)}</voice></speak>'
    )
    spoken = azure_post(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        ssml.encode("utf-8"),
        {
            **auth,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
            "User-Agent": "Antiscam-Bot",
        },
    )
    if not (44 < len(spoken) <= 1_000_000 and spoken.startswith(b"RIFF") and spoken[8:12] == b"WAVE"):
        raise HTTPException(status_code=502, detail="speech_unavailable")

    return VoiceTurn(
        transcript=transcript.strip(),
        reply=reply,
        reply_audio_base64=base64.b64encode(spoken).decode("ascii"),
    )
