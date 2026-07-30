from __future__ import annotations
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional

SUPPORTED_LANGUAGES = {
    "en-IN": "English (India)",
    "hi-IN": "Hindi",
}

SPEAKERS = ["anushka", "abhilash", "manisha", "vidya", "arya", "karun"]
DEFAULT_SPEAKER = "anushka"
STT_MODEL = "saarika:v2.5"
TTS_MODEL = "bulbul:v2"


@dataclass
class SarvamVoice:
    api_key: Optional[str] = None
    base_url: str = "https://api.sarvam.ai"
    language: str = "en-IN"
    speaker: str = DEFAULT_SPEAKER

    def __post_init__(self):
        if self.language not in SUPPORTED_LANGUAGES:
            self.language = "en-IN"
        if self.speaker not in SPEAKERS:
            self.speaker = DEFAULT_SPEAKER

    @property
    def supported_languages(self) -> Dict[str, str]:
        return SUPPORTED_LANGUAGES

    def set_language(self, lang_code: str) -> bool:
        if lang_code in SUPPORTED_LANGUAGES:
            self.language = lang_code
            return True
        return False

    def speech_to_text(self, audio_path: str) -> Dict[str, Any]:
        try:
            import requests
            if not self.api_key:
                raise RuntimeError("no Sarvam API key")
            if not os.path.exists(audio_path):
                raise FileNotFoundError("audio file not found: " + audio_path)
            with open(audio_path, "rb") as f:
                r = requests.post(
                    self.base_url + "/speech-to-text",
                    headers={"api-subscription-key": self.api_key},
                    files={"file": (os.path.basename(audio_path), f, "audio/wav")},
                    data={"language_code": self.language, "model": STT_MODEL},
                    timeout=30
                )
            r.raise_for_status()
            data = r.json()
            return {
                "status": "ok",
                "transcript": data.get("transcript", ""),
                "language": self.language,
                "language_name": SUPPORTED_LANGUAGES[self.language],
            }
        except Exception as e:
            return {
                "status": "fallback",
                "transcript": "",
                "reason": str(e),
                "language": self.language,
            }

    def text_to_speech(self, text: str, out_path: str) -> Dict[str, Any]:
        try:
            import base64
            import requests
            if not self.api_key:
                raise RuntimeError("no Sarvam API key")
            r = requests.post(
                self.base_url + "/text-to-speech",
                headers={"api-subscription-key": self.api_key},
                json={
                    "inputs": [text],
                    "target_language_code": self.language,
                    "speaker": self.speaker,
                    "model": TTS_MODEL,
                },
                timeout=30
            )
            r.raise_for_status()
            audio = base64.b64decode(r.json()["audios"][0])
            with open(out_path, "wb") as f:
                f.write(audio)
            return {
                "status": "ok",
                "path": out_path,
                "language": self.language,
                "language_name": SUPPORTED_LANGUAGES[self.language],
                "speaker": self.speaker,
                "size_bytes": len(audio),
            }
        except Exception as e:
            return {
                "status": "fallback",
                "path": None,
                "reason": str(e),
                "language": self.language,
            }

    def translate(self, text: str, source_lang: str = "en-IN", target_lang: str = "hi-IN") -> Dict[str, Any]:
        try:
            import requests
            if not self.api_key:
                raise RuntimeError("no Sarvam API key")
            if source_lang not in SUPPORTED_LANGUAGES or target_lang not in SUPPORTED_LANGUAGES:
                raise ValueError("unsupported language pair: " + source_lang + " to " + target_lang)
            r = requests.post(
                self.base_url + "/translate",
                headers={"api-subscription-key": self.api_key},
                json={
                    "input": text,
                    "source_language_code": source_lang,
                    "target_language_code": target_lang,
                    "speaker_gender": "Female",
                    "mode": "formal",
                },
                timeout=30
            )
            r.raise_for_status()
            translated = r.json().get("translated_text", "")
            return {
                "status": "ok",
                "original": text,
                "translated": translated,
                "source": source_lang,
                "target": target_lang,
            }
        except Exception as e:
            return {
                "status": "fallback",
                "original": text,
                "translated": text,
                "reason": str(e),
            }

    def record_and_transcribe(self, duration_seconds: int = 5, out_path: str = "recording.wav") -> Dict[str, Any]:
        try:
            import sounddevice as sd
            import soundfile as sf
            sample_rate = 16000
            print("Recording for " + str(duration_seconds) + " seconds... speak now")
            audio = sd.rec(
                int(duration_seconds * sample_rate),
                samplerate=sample_rate,
                channels=1,
                dtype="int16"
            )
            sd.wait()
            sf.write(out_path, audio, sample_rate)
            print("Recording complete. Transcribing...")
            return self.speech_to_text(out_path)
        except ImportError:
            return {
                "status": "fallback",
                "transcript": "",
                "reason": "run: pip install sounddevice soundfile",
            }
        except Exception as e:
            return {
                "status": "fallback",
                "transcript": "",
                "reason": str(e),
            }

    def health(self) -> Dict[str, Any]:
        return {
            "api_key_set": bool(self.api_key),
            "language": self.language,
            "language_name": SUPPORTED_LANGUAGES.get(self.language, "unknown"),
            "speaker": self.speaker,
            "supported_languages": SUPPORTED_LANGUAGES,
            "stt_model": STT_MODEL,
            "tts_model": TTS_MODEL,
        }
