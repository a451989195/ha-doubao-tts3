import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/doubao_tts3"))
from api import SynthesisError, decode_stream

END = {"event": "final", "reason": "TTS_STREAM_FINAL_REASON_CLOSED"}
AUDIO = {"event": "audio", "audio": "YWJj"}


async def lines(*events):
    for event in events:
        yield json.dumps(event).encode() + b"\n"


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_audio(self):
        stream = lines({"event": "ready"}, AUDIO, AUDIO, END)
        self.assertEqual(await decode_stream(stream), b"abcabc")

    async def test_stream_failure(self):
        for stream in (lines(AUDIO), lines(END), lines(AUDIO, {"event": "error"}),
                       lines(AUDIO, {"event": "final", "reason": "failed"})):
            with self.assertRaises(SynthesisError):
                await decode_stream(stream)
