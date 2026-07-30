"""
api/routes/voice.py
─────────────────────────────────────────────────────────────────────────────
Phase 1 Step 6 — Voice / Speech routes (Sarvam AI).

Endpoints:
  POST /api/voice/transcribe   → Speech-to-text (upload WAV file)
  POST /api/voice/synthesize   → Text-to-speech (returns base64 audio)
  POST /api/voice/translate    → Text translation (en-IN ↔ hi-IN)
  GET  /api/voice/health       → Sarvam API key status + config

Backend: SarvamVoice (integrations/voice.py)
  STT model : saarika:v2.5
  TTS model : bulbul:v2
  Speakers  : anushka (default), abhilash, manisha, vidya, arya, karun
  Languages : en-IN (English India), hi-IN (Hindi)

Auth: Bearer token (Header-based, same pattern as all previous routes)
Config: SARVAM_API_KEY environment variable (optional — graceful fallback
        if absent: status="fallback" with reason returned in response body,
        never a 500).
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import base64
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field

from api.security import decode_token

# ─────────────────────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────────────────────
router = APIRouter(tags=["Voice / Speech"])

# ─────────────────────────────────────────────────────────────────────────────
# Constants (mirrored from integrations/voice.py for validation)
# ─────────────────────────────────────────────────────────────────────────────
_SUPPORTED_LANGUAGES: Dict[str, str] = {
    "en-IN": "English (India)",
    "hi-IN": "Hindi",
}
_SPEAKERS: List[str] = [
    "anushka", "abhilash", "manisha", "vidya", "arya", "karun"
]
_DEFAULT_SPEAKER = "anushka"
_DEFAULT_LANGUAGE = "en-IN"

# Temp directory for audio files (cleaned up after each request)
_TMP_DIR = Path(tempfile.gettempdir()) / "lumina_voice"
_TMP_DIR.mkdir(parents=True, exist_ok=True)


# ─────────────────────────────────────────────────────────────────────────────
# Auth dependency (identical pattern to all previous routes)
# ─────────────────────────────────────────────────────────────────────────────
def _require_auth(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1]
    username = decode_token(token)
    if not username:
        raise HTTPException(
            status_code=401,
            detail="invalid or expired token",
        )
    return username


# ─────────────────────────────────────────────────────────────────────────────
# SarvamVoice factory — reads API key from environment
# ─────────────────────────────────────────────────────────────────────────────
def _make_voice(language: str = _DEFAULT_LANGUAGE,
                speaker: str = _DEFAULT_SPEAKER) -> Any:
    """
    Instantiate SarvamVoice with the API key from SARVAM_API_KEY env var.
    Returns the instance regardless of whether the key is set —
    SarvamVoice handles missing key gracefully (status='fallback').
    """
    try:
        from integrations.voice import SarvamVoice
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Voice module unavailable: {exc}",
        )
    api_key = os.environ.get("SARVAM_API_KEY") or None
    return SarvamVoice(
        api_key=api_key,
        language=language,
        speaker=speaker,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Requests
# ─────────────────────────────────────────────────────────────────────────────
class SynthesizeRequest(BaseModel):
    text: str = Field(
        description="Text to convert to speech.",
        min_length=1,
        max_length=500,
        examples=["Hello, welcome to Lumina AI Business Analyst."],
    )
    language: Literal["en-IN", "hi-IN"] = Field(
        default="en-IN",
        description="Target language code.",
    )
    speaker: str = Field(
        default=_DEFAULT_SPEAKER,
        description=(
            f"Speaker voice. One of: {', '.join(_SPEAKERS)}. "
            f"Default: {_DEFAULT_SPEAKER}."
        ),
        examples=["anushka"],
    )
    return_audio_base64: bool = Field(
        default=True,
        description=(
            "If True, include base64-encoded WAV audio in the response. "
            "Set False to skip audio data (faster, metadata only)."
        ),
    )


class TranslateRequest(BaseModel):
    text: str = Field(
        description="Text to translate.",
        min_length=1,
        max_length=1000,
        examples=["Good morning, how are your sales today?"],
    )
    source_lang: Literal["en-IN", "hi-IN"] = Field(
        default="en-IN",
        description="Source language code.",
    )
    target_lang: Literal["en-IN", "hi-IN"] = Field(
        default="hi-IN",
        description="Target language code.",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic models — Responses
# ─────────────────────────────────────────────────────────────────────────────
class TranscribeResponse(BaseModel):
    status: str          = Field(description="'ok' or 'fallback'")
    transcript: str      = Field(description="Transcribed text (empty on fallback)")
    language: str
    language_name: str
    filename: str        = Field(description="Original uploaded filename")
    file_size_bytes: int
    reason: Optional[str] = Field(
        default=None,
        description="Error reason when status='fallback'",
    )


class SynthesizeResponse(BaseModel):
    status: str          = Field(description="'ok' or 'fallback'")
    language: str
    language_name: str
    speaker: str
    size_bytes: Optional[int] = None
    audio_base64: Optional[str] = Field(
        default=None,
        description="Base64-encoded WAV audio (present when return_audio_base64=True)",
    )
    reason: Optional[str] = Field(
        default=None,
        description="Error reason when status='fallback'",
    )


class TranslateResponse(BaseModel):
    status: str
    original: str
    translated: str
    source: str
    source_name: str
    target: str
    target_name: str
    reason: Optional[str] = None


class VoiceHealthResponse(BaseModel):
    api_key_set: bool
    language: str
    language_name: str
    speaker: str
    supported_languages: Dict[str, str]
    speakers: List[str]
    stt_model: str
    tts_model: str
    env_var: str = Field(
        description="Environment variable name for the API key"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/transcribe",
    response_model=TranscribeResponse,
    summary="Speech-to-Text (Transcribe)",
    description=(
        "Upload a WAV audio file and transcribe it to text using "
        "Sarvam AI's saarika:v2.5 model.\n\n"
        "Supported languages: en-IN (English India), hi-IN (Hindi).\n\n"
        "**Requires** `SARVAM_API_KEY` environment variable. "
        "If absent, returns status='fallback' with reason — never a 500 error.\n\n"
        "Set the env var before starting the server:\n"
        "`$env:SARVAM_API_KEY = 'your-key-here'`"
    ),
)
async def transcribe(
    language: str = "en-IN",
    file: UploadFile = File(
        description="WAV audio file to transcribe.",
    ),
    _user: str = Depends(_require_auth),
) -> TranscribeResponse:
    # Validate language
    if language not in _SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unsupported language '{language}'. "
                f"Use one of: {list(_SUPPORTED_LANGUAGES.keys())}"
            ),
        )

    # Read uploaded file
    contents = await file.read()
    file_size = len(contents)

    if file_size == 0:
        raise HTTPException(
            status_code=422,
            detail="Uploaded file is empty.",
        )

    # Write to temp file for SarvamVoice.speech_to_text()
    tmp_path = _TMP_DIR / f"upload_{_user}_{file.filename or 'audio.wav'}"
    try:
        tmp_path.write_bytes(contents)
        voice = _make_voice(language=language)
        result = voice.speech_to_text(str(tmp_path))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Transcription error: {exc}",
        )
    finally:
        # Clean up temp file
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass

    return TranscribeResponse(
        status=result.get("status", "fallback"),
        transcript=result.get("transcript", ""),
        language=result.get("language", language),
        language_name=result.get(
            "language_name",
            _SUPPORTED_LANGUAGES.get(language, language),
        ),
        filename=file.filename or "audio.wav",
        file_size_bytes=file_size,
        reason=result.get("reason"),
    )


@router.post(
    "/synthesize",
    response_model=SynthesizeResponse,
    summary="Text-to-Speech (Synthesize)",
    description=(
        "Convert text to speech using Sarvam AI's bulbul:v2 model.\n\n"
        "Supported speakers: anushka (default), abhilash, manisha, vidya, arya, karun.\n\n"
        "Supported languages: en-IN (English India), hi-IN (Hindi).\n\n"
        "Returns base64-encoded WAV audio in the response body when "
        "`return_audio_base64=True`.\n\n"
        "**Requires** `SARVAM_API_KEY` environment variable. "
        "Returns status='fallback' with reason if absent or API fails."
    ),
)
def synthesize(
    body: SynthesizeRequest,
    _user: str = Depends(_require_auth),
) -> SynthesizeResponse:
    # Validate speaker
    if body.speaker not in _SPEAKERS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unknown speaker '{body.speaker}'. "
                f"Choose from: {_SPEAKERS}"
            ),
        )

    # Output path for the generated audio
    out_path = str(_TMP_DIR / f"tts_{_user}_{body.speaker}.wav")

    try:
        voice = _make_voice(language=body.language, speaker=body.speaker)
        result = voice.text_to_speech(body.text, out_path)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Synthesis error: {exc}",
        )

    # Read audio and encode to base64 if requested
    audio_b64: Optional[str] = None
    size_bytes: Optional[int] = result.get("size_bytes")

    if result.get("status") == "ok" and body.return_audio_base64:
        try:
            audio_bytes = Path(out_path).read_bytes()
            audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")
            size_bytes = len(audio_bytes)
        except Exception:
            pass
        finally:
            # Clean up temp file
            try:
                Path(out_path).unlink(missing_ok=True)
            except Exception:
                pass

    return SynthesizeResponse(
        status=result.get("status", "fallback"),
        language=result.get("language", body.language),
        language_name=result.get(
            "language_name",
            _SUPPORTED_LANGUAGES.get(body.language, body.language),
        ),
        speaker=result.get("speaker", body.speaker),
        size_bytes=size_bytes,
        audio_base64=audio_b64,
        reason=result.get("reason"),
    )


@router.post(
    "/translate",
    response_model=TranslateResponse,
    summary="Text Translation",
    description=(
        "Translate text between supported language pairs using Sarvam AI.\n\n"
        "**Supported pairs:** en-IN ↔ hi-IN.\n\n"
        "**Requires** `SARVAM_API_KEY` environment variable. "
        "Returns status='fallback' with original text if absent or API fails."
    ),
)
def translate(
    body: TranslateRequest,
    _user: str = Depends(_require_auth),
) -> TranslateResponse:
    if body.source_lang == body.target_lang:
        raise HTTPException(
            status_code=422,
            detail="source_lang and target_lang must be different.",
        )

    try:
        voice = _make_voice(language=body.source_lang)
        result = voice.translate(
            text=body.text,
            source_lang=body.source_lang,
            target_lang=body.target_lang,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Translation error: {exc}",
        )

    return TranslateResponse(
        status=result.get("status", "fallback"),
        original=result.get("original", body.text),
        translated=result.get("translated", body.text),
        source=body.source_lang,
        source_name=_SUPPORTED_LANGUAGES.get(body.source_lang, body.source_lang),
        target=body.target_lang,
        target_name=_SUPPORTED_LANGUAGES.get(body.target_lang, body.target_lang),
        reason=result.get("reason"),
    )


@router.get(
    "/health",
    response_model=VoiceHealthResponse,
    summary="Voice Service Health",
    description=(
        "Check Sarvam AI configuration status. "
        "Returns whether the API key is set, current defaults, "
        "supported languages and speakers.\n\n"
        "Does NOT make a live API call — purely config inspection."
    ),
)
def voice_health(
    _user: str = Depends(_require_auth),
) -> VoiceHealthResponse:
    try:
        voice = _make_voice()
        h = voice.health()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Voice health check failed: {exc}",
        )

    return VoiceHealthResponse(
        api_key_set=h.get("api_key_set", False),
        language=h.get("language", _DEFAULT_LANGUAGE),
        language_name=h.get("language_name", "English (India)"),
        speaker=h.get("speaker", _DEFAULT_SPEAKER),
        supported_languages=h.get("supported_languages", _SUPPORTED_LANGUAGES),
        speakers=_SPEAKERS,
        stt_model=h.get("stt_model", "saarika:v2.5"),
        tts_model=h.get("tts_model", "bulbul:v2"),
        env_var="SARVAM_API_KEY",
    )


