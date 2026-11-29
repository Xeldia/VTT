"""
VTT — Transcription module
Sends WAV audio bytes to Gemini and returns the transcribed text.
"""

import os
import io
import tempfile
import pathlib
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

TRANSCRIBE_PROMPT = (
    "Transcribe the spoken audio exactly as said. Output only the transcribed text — "
    "no labels, no punctuation corrections unless they were clearly spoken "
    "(like 'comma', 'period'), no commentary. "
    "If the audio is silent or unintelligible, output exactly: [inaudible]"
)


def _configure():
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key or api_key == "your_api_key_here":
        raise ValueError(
            "GEMINI_API_KEY is not set.\n"
            "Open .env in the VTT folder and add your key from:\n"
            "https://aistudio.google.com/apikey"
        )
    genai.configure(api_key=api_key)


def transcribe(wav_bytes: bytes, model_id: str = "gemini-2.0-flash") -> str:
    """Upload WAV bytes to Gemini and return the transcription."""
    _configure()

    # The Files API needs a path, so spool the audio to a temp file.
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(wav_bytes)
        tmp_path = pathlib.Path(tmp.name)

    try:
        audio_file = genai.upload_file(path=tmp_path, mime_type="audio/wav")

        model = genai.GenerativeModel(model_id)
        response = model.generate_content([TRANSCRIBE_PROMPT, audio_file])

        try:
            audio_file.delete()
        except Exception:
            pass

        text = response.text.strip()
        return text if text else "[inaudible]"
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass
