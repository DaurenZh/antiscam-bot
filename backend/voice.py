import base64
import io
import json
import logging
import os
import re
import wave
from http.client import HTTPException as HTTPClientError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

from fastapi import HTTPException
from calls import Language

SAMPLE_RATE = 16_000
MAX_SECONDS = 12
MAX_AUDIO_BYTES = SAMPLE_RATE * MAX_SECONDS * 2 + 1024

VOICES = {
    "kk": ("kk-KZ", "kk-KZ-AigulNeural"),
    "ru": ("ru-RU", "ru-RU-SvetlanaNeural"),
    "en": ("en-US", "en-US-JennyNeural"),
}

logger = logging.getLogger(__name__)


def audio_duration(audio: bytes, *, incoming: bool = False) -> float:
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            frames = wav.getnframes()
            if frames <= 0 or len(wav.readframes(frames)) != frames * wav.getsampwidth() * wav.getnchannels():
                raise wave.Error("incomplete audio")
            if incoming and not (
                wav.getnchannels() == 1 and wav.getsampwidth() == 2
                and wav.getframerate() == SAMPLE_RATE and frames <= SAMPLE_RATE * MAX_SECONDS
            ):
                raise wave.Error("unsupported audio format")
            return frames / wav.getframerate()
    except (EOFError, wave.Error) as error:
        status = 422 if incoming else 502
        detail = "invalid_audio" if incoming else "speech_unavailable"
        raise HTTPException(status_code=status, detail=detail) from error


def azure_post(url: str, body: bytes, headers: dict[str, str]) -> bytes:
    try:
        with urlopen(Request(url, data=body, headers=headers, method="POST"), timeout=12) as response:
            return response.read(1_000_001)
    except (OSError, HTTPClientError) as error:
        logger.warning("Azure Speech request failed (%s)", type(error).__name__)
        raise HTTPException(status_code=502, detail="speech_unavailable") from error


def speech_config():
    key = os.getenv("AZURE_SPEECH_KEY", "").strip()
    resource = os.getenv("AZURE_SPEECH_RESOURCE", "").strip().lower()
    region = os.getenv("AZURE_SPEECH_REGION", "").strip().lower()
    if not key or not re.fullmatch(r"[a-z0-9-]+", resource) or not re.fullmatch(r"[a-z0-9-]+", region):
        raise HTTPException(status_code=503, detail="speech_not_configured")

    return resource, region, {"Ocp-Apim-Subscription-Key": key}


def recognize(language: Language, audio: bytes) -> str:
    resource, _, auth = speech_config()
    locale, _ = VOICES[language]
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

    return transcript.strip()[:2000].rstrip()


def synthesize(language: Language, reply: str) -> tuple[str, float]:
    _, region, auth = speech_config()
    locale, voice = VOICES[language]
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

    return base64.b64encode(spoken).decode("ascii"), audio_duration(spoken)
