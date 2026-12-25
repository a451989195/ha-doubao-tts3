import asyncio
import importlib.util
import sys
import types
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "custom_components"


def load_tts_module():
    """Load doubao_tts3.tts using lightweight Home Assistant stubs."""
    class HomeAssistantError(Exception):
        pass

    @dataclass
    class TTSAudioRequest:
        language: str
        options: dict
        message_gen: object

    @dataclass
    class TTSAudioResponse:
        extension: str
        data_gen: object

    @dataclass
    class Voice:
        voice_id: str
        name: str

    class TextToSpeechEntity:
        def async_supports_streaming_input(self):
            return (
                self.__class__.async_stream_tts_audio
                is not TextToSpeechEntity.async_stream_tts_audio
            )

        async def async_stream_tts_audio(self, request):
            raise NotImplementedError

    ha = types.ModuleType("homeassistant")
    components = types.ModuleType("homeassistant.components")
    tts_mod = types.ModuleType("homeassistant.components.tts")
    tts_mod.TTSAudioRequest = TTSAudioRequest
    tts_mod.TTSAudioResponse = TTSAudioResponse
    tts_mod.TextToSpeechEntity = TextToSpeechEntity
    tts_mod.Voice = Voice
    exceptions = types.ModuleType("homeassistant.exceptions")
    exceptions.HomeAssistantError = HomeAssistantError
    helpers = types.ModuleType("homeassistant.helpers")
    aiohttp_client = types.ModuleType("homeassistant.helpers.aiohttp_client")
    aiohttp_client.async_get_clientsession = lambda hass: object()

    pkg_name = "doubao_tts3_testpkg"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(ROOT / "doubao_tts3")]

    stubs = {
        "homeassistant": ha,
        "homeassistant.components": components,
        "homeassistant.components.tts": tts_mod,
        "homeassistant.exceptions": exceptions,
        "homeassistant.helpers": helpers,
        "homeassistant.helpers.aiohttp_client": aiohttp_client,
        pkg_name: pkg,
    }

    with patch.dict(sys.modules, stubs):
        api_spec = importlib.util.spec_from_file_location(
            f"{pkg_name}.api", ROOT / "doubao_tts3/api.py"
        )
        api_mod = importlib.util.module_from_spec(api_spec)
        sys.modules[f"{pkg_name}.api"] = api_mod
        api_spec.loader.exec_module(api_mod)

        mod_spec = importlib.util.spec_from_file_location(
            f"{pkg_name}.tts", ROOT / "doubao_tts3/tts.py"
        )
        mod = importlib.util.module_from_spec(mod_spec)
        sys.modules[f"{pkg_name}.tts"] = mod
        mod_spec.loader.exec_module(mod)

    return mod, api_mod, TTSAudioRequest, HomeAssistantError


class FakeEntry:
    def __init__(self, api_key="dummy-key", options=None):
        self.entry_id = "entry-1"
        self.data = {"api_key": api_key} if api_key is not None else {}
        self.options = options or {}


async def text_gen(*parts):
    for part in parts:
        yield part


class EntityStreamingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tts_mod, self.api_mod, self.TTSAudioRequest, self.HAError = load_tts_module()
        self.entity = self.tts_mod.DoubaoTTS3(FakeEntry())
        self.entity.hass = object()

    async def test_supports_streaming_input_and_joins_message_chunks(self):
        self.assertTrue(self.entity.async_supports_streaming_input())
        seen = {}

        async def fake_stream(session, key, text, voice, speed, *, timeout):
            seen.update(text=text, voice=voice, speed=speed, timeout=timeout)
            yield b"chunk1"
            yield b"chunk2"

        with patch.object(self.tts_mod, "synthesize_stream", fake_stream):
            resp = await self.entity.async_stream_tts_audio(
                self.TTSAudioRequest("zh", {}, text_gen("你好", "，杭州。"))
            )
            self.assertEqual(resp.extension, "mp3")
            out = [chunk async for chunk in resp.data_gen]

        self.assertEqual(out, [b"chunk1", b"chunk2"])
        self.assertEqual(seen["text"], "你好，杭州。")
        self.assertEqual(seen["voice"], self.api_mod.DEFAULT_VOICE)
        self.assertEqual(seen["speed"], 1.0)

    async def test_fallback_once_on_pre_first_byte_transient_error(self):
        for err_code in ("invalid_audio", "service_error", "cannot_connect"):
            with self.subTest(err_code=err_code):
                calls = []

                async def failing_stream(*args, **kwargs):
                    calls.append(("stream", kwargs["timeout"]))
                    raise self.api_mod.SynthesisError(err_code)
                    yield b""  # pragma: no cover

                async def ok_buffered(*args, **kwargs):
                    calls.append(("buffered", kwargs["timeout"]))
                    return b"full-mp3"

                with (
                    patch.object(self.tts_mod, "synthesize_stream", failing_stream),
                    patch.object(self.tts_mod, "synthesize", ok_buffered),
                    self.assertLogs(self.tts_mod._LOGGER, level="WARNING") as logs,
                ):
                    resp = await self.entity.async_stream_tts_audio(
                        self.TTSAudioRequest("zh", {}, text_gen("长回答测试"))
                    )
                    out = [chunk async for chunk in resp.data_gen]

                self.assertEqual(out, [b"full-mp3"])
                self.assertEqual([c[0] for c in calls], ["stream", "buffered"])
                self.assertLessEqual(calls[1][1], self.api_mod.TOTAL_TIMEOUT)
                self.assertIn(err_code, logs.output[0])
                self.assertNotIn("dummy-key", logs.output[0])

    async def test_no_fallback_on_auth_rate_limit_or_budget_exhausted(self):
        for err_code in ("invalid_auth", "not_granted", "rate_limit", "invalid_input"):
            with self.subTest(err_code=err_code):
                buffered_called = False

                async def failing_stream(*args, **kwargs):
                    raise self.api_mod.SynthesisError(err_code)
                    yield b""  # pragma: no cover

                async def buffered(*args, **kwargs):
                    nonlocal buffered_called
                    buffered_called = True
                    return b"should-not-run"

                with (
                    patch.object(self.tts_mod, "synthesize_stream", failing_stream),
                    patch.object(self.tts_mod, "synthesize", buffered),
                    self.assertLogs(self.tts_mod._LOGGER, level="ERROR") as logs,
                ):
                    resp = await self.entity.async_stream_tts_audio(
                        self.TTSAudioRequest("zh", {}, text_gen("测试"))
                    )
                    with self.assertRaises(self.HAError) as ctx:
                        _ = [chunk async for chunk in resp.data_gen]

                self.assertFalse(buffered_called)
                self.assertEqual(str(ctx.exception), f"Doubao TTS 3.0: {err_code}")
                self.assertIn(err_code, logs.output[0])

    async def test_no_fallback_when_timeout_budget_low(self):
        buffered_called = False

        async def slow_fail(*args, **kwargs):
            raise self.api_mod.SynthesisError("cannot_connect")
            yield b""  # pragma: no cover

        async def buffered(*args, **kwargs):
            nonlocal buffered_called
            buffered_called = True
            return b"no"

        fake_loop = types.SimpleNamespace(time=lambda: next(ticks))
        ticks = iter([0.0, 42.0])
        with (
            patch.object(self.tts_mod.asyncio, "get_running_loop", return_value=fake_loop),
            patch.object(self.tts_mod, "synthesize_stream", slow_fail),
            patch.object(self.tts_mod, "synthesize", buffered),
            self.assertLogs(self.tts_mod._LOGGER, level="ERROR"),
        ):
            resp = await self.entity.async_stream_tts_audio(
                self.TTSAudioRequest("zh", {}, text_gen("测试"))
            )
            with self.assertRaises(self.HAError) as ctx:
                _ = [chunk async for chunk in resp.data_gen]

        self.assertFalse(buffered_called)
        self.assertEqual(str(ctx.exception), "Doubao TTS 3.0: cannot_connect")

    async def test_no_fallback_after_first_chunk_emitted(self):
        buffered_called = False
        secret = "UPSTREAM-SECRET-MIDSTREAM"

        async def mid_stream_fail(*args, **kwargs):
            yield b"first-chunk"
            raise self.api_mod.SynthesisError(secret)

        async def buffered(*args, **kwargs):
            nonlocal buffered_called
            buffered_called = True
            return b"duplicate-full-mp3"

        chunks = []
        with (
            patch.object(self.tts_mod, "synthesize_stream", mid_stream_fail),
            patch.object(self.tts_mod, "synthesize", buffered),
            self.assertLogs(self.tts_mod._LOGGER, level="ERROR") as logs,
        ):
            resp = await self.entity.async_stream_tts_audio(
                self.TTSAudioRequest("zh", {}, text_gen("测试"))
            )
            with self.assertRaises(self.HAError) as ctx:
                async for chunk in resp.data_gen:
                    chunks.append(chunk)

        self.assertEqual(chunks, [b"first-chunk"])
        self.assertFalse(buffered_called)
        self.assertEqual(str(ctx.exception), "Doubao TTS 3.0: service_error")
        self.assertNotIn(secret, str(ctx.exception))
        self.assertNotIn(secret, logs.output[0])

    async def test_fallback_failure_does_not_leak_raw_error(self):
        secret = "RAW-API-KEY-LEAK"

        async def fail_stream(*args, **kwargs):
            raise self.api_mod.SynthesisError("service_error")
            yield b""  # pragma: no cover

        async def fail_buffered(*args, **kwargs):
            raise RuntimeError(secret)

        with (
            patch.object(self.tts_mod, "synthesize_stream", fail_stream),
            patch.object(self.tts_mod, "synthesize", fail_buffered),
            self.assertLogs(self.tts_mod._LOGGER, level="WARNING") as logs,
        ):
            resp = await self.entity.async_stream_tts_audio(
                self.TTSAudioRequest("zh", {}, text_gen("测试"))
            )
            with self.assertRaises(self.HAError) as ctx:
                _ = [chunk async for chunk in resp.data_gen]

        self.assertEqual(str(ctx.exception), "Doubao TTS 3.0: service_error")
        self.assertNotIn(secret, str(ctx.exception))
        self.assertNotIn(secret, "\n".join(logs.output))

    async def test_invalid_inputs_and_legacy_buffered_method(self):
        with self.assertLogs(self.tts_mod._LOGGER, level="ERROR"):
            with self.assertRaises(self.HAError) as ctx:
                await self.entity.async_stream_tts_audio(
                    self.TTSAudioRequest("zh", {"speed": True}, text_gen("测试"))
                )
            self.assertEqual(str(ctx.exception), "Doubao TTS 3.0: invalid_input")

        async def ok_buffered(*args, **kwargs):
            return b"legacy-mp3"

        with patch.object(self.tts_mod, "synthesize", ok_buffered):
            self.assertEqual(
                await self.entity.async_get_tts_audio("你好", "zh", {}),
                ("mp3", b"legacy-mp3"),
            )

        async def bad_buffered(*args, **kwargs):
            raise self.api_mod.SynthesisError("raw-secret-error")

        with (
            patch.object(self.tts_mod, "synthesize", bad_buffered),
            self.assertLogs(self.tts_mod._LOGGER, level="ERROR") as logs,
        ):
            self.assertEqual(
                await self.entity.async_get_tts_audio("你好", "zh", {}),
                (None, None),
            )
            self.assertIn("service_error", logs.output[0])
            self.assertNotIn("raw-secret-error", logs.output[0])
