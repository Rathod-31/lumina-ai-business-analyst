"""Test Sarvam Voice - TTS."""
import os
from dotenv import load_dotenv
from integrations.voice import SarvamVoice

load_dotenv()

api_key = os.getenv("SARVAM_API_KEY")
print(f"Sarvam Key: {api_key[:20]}...")
print()

voice = SarvamVoice(api_key=api_key)

print("Testing Text-to-Speech...")
result = voice.text_to_speech(
    text="Hello from Lumina AI Business Analyst. North region Q3 report is ready.",
    out_path="lumina_test.wav"
)

print(f"Result: {result}")
print()

if result.get("status") == "ok":
    print(f"Audio saved: {result.get('path')}")
    print("Opening audio file...")
    os.startfile("lumina_test.wav")
else:
    print(f"Status: {result}")

