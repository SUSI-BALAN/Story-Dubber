import unittest
import hashlib
import math
import tempfile
import wave
from pathlib import Path

import tts_engine
import video_maker


class PacingVoiceTests(unittest.TestCase):
    def test_emotions_keep_explicit_voice_settings(self):
        for emotion in ("Calm", "Angry", "Sad", "Happy", "Teasing", "Whisper"):
            preset = tts_engine._resolve_preset("Female", {
                "gender": "female", "emotion": emotion, "voice": "ta-IN-PallaviNeural",
                "pitch": "+4Hz", "rate": "+2%",
            })
            self.assertEqual(preset["gender"], "female")
            self.assertEqual(preset["emotion"], emotion)
            self.assertEqual(preset["pitch"], "+4Hz")
            self.assertEqual(preset["rate"], "+2%")

    def test_changed_emotion_invalidates_only_its_voice_fingerprint(self):
        block = {"gender": "male", "emotion": "Calm"}
        calm = tts_engine._resolve_preset("Male", block)
        happy = tts_engine._resolve_preset("Male", {**block, "emotion": "Happy"})
        key = lambda preset: tts_engine._tts_fingerprint("வணக்கம்", "Male", preset, "edge-tts", None, None)
        self.assertEqual(key(calm), key(tts_engine._resolve_preset("Male", block)))
        self.assertNotEqual(key(calm), key(happy))

    def test_outer_trim_preserves_source_and_internal_pause(self):
        ffmpeg = video_maker._find_ffmpeg()
        if not ffmpeg:
            self.skipTest("FFmpeg unavailable")
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source.wav"
            rate = 16000
            # Silence, speech-like tone, intentional internal pause, tone, silence.
            parts = ((0.5, False), (0.4, True), (0.4, False), (0.4, True), (0.5, False))
            with wave.open(str(source), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(rate)
                for length, voiced in parts:
                    samples = bytearray()
                    for n in range(int(length * rate)):
                        value = int(10000 * math.sin(2 * math.pi * 220 * n / rate)) if voiced else 0
                        samples.extend(value.to_bytes(2, "little", signed=True))
                    out.writeframes(samples)
            original = hashlib.sha256(source.read_bytes()).digest()
            target, duration = video_maker._natural_pacing_audio(ffmpeg, str(source), temp, 2.2)
            self.assertNotEqual(target, str(source))
            self.assertGreater(duration, 1.25)  # two tones plus internal 0.4 s pause
            self.assertLess(duration, 1.65)
            self.assertEqual(original, hashlib.sha256(source.read_bytes()).digest())
            self.assertEqual((target, duration), video_maker._natural_pacing_audio(ffmpeg, str(source), temp, 2.2))


if __name__ == "__main__":
    unittest.main()
