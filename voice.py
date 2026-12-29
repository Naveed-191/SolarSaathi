"""
SolarSaathi AI - voice for the terminal chat (Azure AI Speech)

  listen()  -> microphone to text   (SPEECH_LANGUAGE: en-US English, or ur-PK Urdu)
  speak()   -> agent reply as audio (neural voice)

Used by:  python agent.py --voice
Keys in .env:  SPEECH_KEY (same key as CONTENT_UNDERSTANDING_KEY), SPEECH_REGION=eastus
"""

import os
import re

import azure.cognitiveservices.speech as speechsdk
from dotenv import load_dotenv

load_dotenv()

SPEECH_KEY = os.getenv("SPEECH_KEY") or os.getenv("CONTENT_UNDERSTANDING_KEY", "")
SPEECH_REGION = os.getenv("SPEECH_REGION", "eastus")
VOICE_NAME = os.getenv("SPEECH_VOICE", "en-US-AvaMultilingualNeural")
LANGUAGE = os.getenv("SPEECH_LANGUAGE", "en-US")   # en-US (English) or ur-PK (Urdu)


def _config():
    config = speechsdk.SpeechConfig(subscription=SPEECH_KEY, region=SPEECH_REGION)
    config.speech_synthesis_voice_name = VOICE_NAME
    return config


def listen() -> str:
    """Listen once on the default microphone and return the text ('' if nothing heard)."""
    config = _config()
    config.speech_recognition_language = LANGUAGE
    recognizer = speechsdk.SpeechRecognizer(
        speech_config=config,
        audio_config=speechsdk.audio.AudioConfig(use_default_microphone=True),
    )
    print("   🎙️  Listening... (speak now)")
    result = recognizer.recognize_once_async().get()

    if result.reason == speechsdk.ResultReason.RecognizedSpeech:
        return result.text
    if result.reason == speechsdk.ResultReason.Canceled:
        details = result.cancellation_details
        print(f"   ❌ Speech error: {details.reason} {details.error_details}")
    else:
        print("   (I did not hear anything, please try again)")
    return ""


def _clean_for_speech(text: str) -> str:
    """Make the reply easy to listen to: no markdown, links or table lines."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)      # [label](url) -> label
    text = re.sub(r"https?://\S+", "", text)                    # bare links
    lines = []
    for line in text.splitlines():
        if re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", line):        # table separator |---|
            continue
        line = line.replace("|", ", ")
        line = re.sub(r"[*#_`>]", "", line)
        lines.append(line.strip(" ,"))
    return "\n".join(l for l in lines if l)


def speak(text: str) -> None:
    """Read the agent's reply aloud on the default speaker."""
    clean = _clean_for_speech(text)
    if not clean:
        return
    synthesizer = speechsdk.SpeechSynthesizer(speech_config=_config())
    result = synthesizer.speak_text_async(clean).get()
    if result.reason == speechsdk.ResultReason.Canceled:
        print(f"   ❌ Voice error: {result.cancellation_details.error_details}")


# ---------- used by the Streamlit app (app.py) ----------

def transcribe_wav(path: str) -> str:
    """Speech-to-text for a recorded WAV file (browser microphone in app.py)."""
    config = _config()
    config.speech_recognition_language = LANGUAGE
    recognizer = speechsdk.SpeechRecognizer(
        speech_config=config, audio_config=speechsdk.audio.AudioConfig(filename=path)
    )
    result = recognizer.recognize_once_async().get()
    if result.reason == speechsdk.ResultReason.RecognizedSpeech:
        return result.text
    if result.reason == speechsdk.ResultReason.Canceled:
        raise RuntimeError(result.cancellation_details.error_details)
    return ""


def speech_bytes(text: str) -> bytes:
    """Text-to-speech as WAV bytes (played in the browser by app.py)."""
    clean = _clean_for_speech(text)
    if not clean:
        return b""
    synthesizer = speechsdk.SpeechSynthesizer(speech_config=_config(), audio_config=None)
    result = synthesizer.speak_text_async(clean).get()
    if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
        return result.audio_data
    raise RuntimeError(result.cancellation_details.error_details)


# Quick test: python voice.py
if __name__ == "__main__":
    speak("Assalam o Alaikum! I am SolarSaathi. Please say something after the beep.")
    heard = listen()
    print("You said:", heard)
    if heard:
        speak(f"You said: {heard}")

