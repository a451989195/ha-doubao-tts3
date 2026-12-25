import asyncio
import base64
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import aiohttp
from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/doubao_tts3"))
import api
from api import (
    DEFAULT_VOICE,
    SynthesisError,
    build_request,
    decode_stream,
    iter_audio_stream,
    safe_error_code,
    synthesize,
    synthesize_stream,
)

END = {"event": "final", "reason": "TTS_STREAM_FINAL_REASON_CLOSED"}
AUDIO = {"event": "audio", "audio": "YWJj"}
AUDIO2 = {"event": "audio", "audio": base64.b64encode(b"defg").decode()}


async def lines(*events):
    for event in events:
        if isinstance(event, bytes):
            yield event
        else:
            yield json.dumps(event).encode() + b"\n"


class StreamDecodeTests(unittest.IsolatedAsyncioTestCase):
    async def test_audio_and_buffered_decode(self):
        self.assertEqual(
            await decode_stream(lines(b"\n", {"event": "ready"}, AUDIO, {"event": "audio", "audio": ""}, AUDIO2, END)),
            b"abcdefg",
        )

    async def test_incremental_streaming_before_eof(self):
        release_second = asyncio.Event()
        first_seen = asyncio.Event()

        async def staged_lines():
            yield json.dumps({"event": "ready"}).encode() + b"\n"
            yield json.dumps(AUDIO).encode() + b"\n"
            await release_second.wait()
            yield json.dumps(AUDIO2).encode() + b"\n"
            yield json.dumps(END).encode() + b"\n"

        chunks = []

        async def consume():
            async for chunk in iter_audio_stream(staged_lines()):
                chunks.append(chunk)
                if len(chunks) == 1:
                    first_seen.set()

        task = asyncio.create_task(consume())
        await asyncio.wait_for(first_seen.wait(), timeout=1.0)
        self.assertEqual(chunks, [b"abc"])
        self.assertFalse(task.done())
        release_second.set()
        await asyncio.wait_for(task, timeout=1.0)
        self.assertEqual(chunks, [b"abc", b"defg"])

    async def test_empty_audio_rejected(self):
        cases = (
            (),
            (b"\n", b"   \r\n"),
            ({"event": "ready"}, END),
            (END,),
            ({"event": "audio", "audio": ""}, END),
        )
        for events in cases:
            with self.subTest(events=events):
                with self.assertRaises(SynthesisError) as ctx:
                    await decode_stream(lines(*events))
                self.assertEqual(str(ctx.exception), "invalid_audio")

    async def test_bad_frames_rejected_without_leaking_payload(self):
        secret = "SECRET-UPSTREAM-TOKEN-123"
        bad_events = (
            f"not-json-{secret}\n".encode(),
            b"\xff\xfe" + secret.encode() + b"\n",
            b"[]\n",
            b"123\n",
            b"null\n",
            json.dumps(f"str-{secret}").encode() + b"\n",
            {"event": "audio"},
            {"event": "audio", "audio": 123},
            {"event": "audio", "audio": None},
            {"event": "audio", "audio": f"bad!{secret}!"},
            {"event": "audio", "audio": "YWJj "},
        )
        for bad in bad_events:
            with self.subTest(bad=bad):
                with self.assertRaises(SynthesisError) as ctx:
                    await decode_stream(lines(bad, END))
                self.assertEqual(str(ctx.exception), "invalid_audio")
                self.assertNotIn(secret, str(ctx.exception))
                self.assertIsNone(ctx.exception.__cause__)

    async def test_missing_or_invalid_final_frame(self):
        for events in (
            (AUDIO,),
            (AUDIO, AUDIO2),
            (AUDIO, {"event": "final"}),
            (AUDIO, {"event": "final", "reason": "failed"}),
        ):
            with self.subTest(events=events):
                chunks = []
                with self.assertRaises(SynthesisError) as ctx:
                    async for chunk in iter_audio_stream(lines(*events)):
                        chunks.append(chunk)
                self.assertEqual(str(ctx.exception), "invalid_audio")
                self.assertEqual(chunks[0], b"abc")

    async def test_mid_stream_error_and_bad_frame_propagate_safely(self):
        secret = "sk-upstream-secret-value"
        cases = (
            ({"event": "error", "message": secret}, "service_error"),
            (f"{{broken {secret}\n".encode(), "invalid_audio"),
            ({"event": "audio", "audio": f"invalid!{secret}"}, "invalid_audio"),
        )
        for failing_event, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                chunks = []
                with self.assertRaises(SynthesisError) as ctx:
                    async for chunk in iter_audio_stream(lines(AUDIO, failing_event, END)):
                        chunks.append(chunk)
                self.assertEqual(chunks, [b"abc"])
                self.assertEqual(str(ctx.exception), expected_code)
                self.assertNotIn(secret, str(ctx.exception))
                self.assertIsNone(ctx.exception.__cause__)

    async def test_error_before_first_chunk(self):
        secret = "upstream-private-detail"
        with self.assertRaises(SynthesisError) as ctx:
            await decode_stream(lines({"event": "error", "message": secret}, AUDIO, END))
        self.assertEqual(str(ctx.exception), "service_error")
        self.assertNotIn(secret, str(ctx.exception))

    async def test_param_validation_and_safe_error_code(self):
        for args in (
            ("", DEFAULT_VOICE, 1.0),
            ("   ", DEFAULT_VOICE, 1.0),
            ("你好", "unknown_voice", 1.0),
            ("你好", DEFAULT_VOICE, 0.4),
            ("你好", DEFAULT_VOICE, 2.1),
            ("你好", DEFAULT_VOICE, True),
            ("你好", DEFAULT_VOICE, float("nan")),
            ("你好", DEFAULT_VOICE, float("inf")),
        ):
            with self.subTest(args=args):
                with self.assertRaises(SynthesisError) as ctx:
                    build_request(*args)
                self.assertEqual(str(ctx.exception), "invalid_input")
        self.assertEqual(safe_error_code(SynthesisError("rate_limit")), "rate_limit")
        self.assertEqual(safe_error_code(SynthesisError("secret leaked")), "service_error")


class HttpStreamingTests(unittest.IsolatedAsyncioTestCase):
    async def _start_server(self, handler):
        app = web.Application()
        app.router.add_post("/tts/{voice}", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        self.addAsyncCleanup(runner.cleanup)
        return f"http://127.0.0.1:{port}/tts/{{voice}}"

    async def test_http_chunked_streaming_delivers_first_chunk_early(self):
        release_second = asyncio.Event()
        headers_seen = {}

        async def handler(request):
            headers_seen["key"] = request.headers.get("X-Api-Key")
            headers_seen["req_id"] = request.headers.get("X-Request-Id")
            resp = web.StreamResponse(status=200, headers={"Content-Type": "application/x-ndjson"})
            await resp.prepare(request)
            await resp.write(json.dumps({"event": "ready"}).encode() + b"\n")
            await resp.write(json.dumps(AUDIO).encode() + b"\n")
            await release_second.wait()
            await resp.write(json.dumps(AUDIO2).encode() + b"\n")
            await resp.write(json.dumps(END).encode() + b"\n")
            await resp.write_eof()
            return resp

        url_tpl = await self._start_server(handler)
        chunks = []
        with patch.object(api, "API_URL_TEMPLATE", url_tpl):
            async with aiohttp.ClientSession() as session:
                stream = synthesize_stream(session, "dummy-key", "你好", DEFAULT_VOICE, 1.0)
                first = await asyncio.wait_for(anext(stream), timeout=1.0)
                chunks.append(first)
                self.assertEqual(first, b"abc")
                self.assertEqual(headers_seen["key"], "dummy-key")
                self.assertTrue(headers_seen["req_id"])
                release_second.set()
                async for chunk in stream:
                    chunks.append(chunk)
        self.assertEqual(chunks, [b"abc", b"defg"])

    async def test_http_status_codes_and_no_redirect(self):
        for status, expected in (
            (401, "invalid_auth"),
            (403, "not_granted"),
            (429, "rate_limit"),
            (302, "service_error"),
            (500, "service_error"),
        ):
            with self.subTest(status=status):
                async def handler(request, st=status):
                    headers = {"Location": "http://127.0.0.1:1/leak"} if st == 302 else {}
                    return web.Response(status=st, text="upstream-secret-body", headers=headers)

                url_tpl = await self._start_server(handler)
                with patch.object(api, "API_URL_TEMPLATE", url_tpl):
                    async with aiohttp.ClientSession() as session:
                        with self.assertRaises(SynthesisError) as ctx:
                            await synthesize(session, "dummy-key", "你好", DEFAULT_VOICE, 1.0)
                        self.assertEqual(str(ctx.exception), expected)
                        self.assertNotIn("upstream-secret-body", str(ctx.exception))

    async def test_http_empty_key_and_mid_stream_disconnect(self):
        async def drop_handler(request):
            resp = web.StreamResponse(status=200, headers={"Content-Type": "application/x-ndjson"})
            await resp.prepare(request)
            await resp.write(json.dumps(AUDIO).encode() + b"\n")
            request.transport.close()
            return resp

        url_tpl = await self._start_server(drop_handler)
        with patch.object(api, "API_URL_TEMPLATE", url_tpl):
            async with aiohttp.ClientSession() as session:
                with self.assertRaises(SynthesisError) as ctx:
                    await synthesize(session, "   ", "你好", DEFAULT_VOICE, 1.0)
                self.assertEqual(str(ctx.exception), "invalid_auth")

                chunks = []
                with self.assertRaises(SynthesisError) as ctx:
                    async for chunk in synthesize_stream(session, "dummy-key", "你好", DEFAULT_VOICE, 1.0):
                        chunks.append(chunk)
                self.assertEqual(chunks, [b"abc"])
                self.assertIn(str(ctx.exception), ("invalid_audio", "cannot_connect"))

    async def test_oversized_line_maps_to_invalid_audio(self):
        class FakeContent:
            def __aiter__(self):
                return self

            async def __anext__(self):
                raise ValueError("Chunk too big SECRET-LINE")

        class FakeResponse:
            status = 200
            content = FakeContent()

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        class FakeSession:
            def post(self, *args, **kwargs):
                return FakeResponse()

        with self.assertRaises(SynthesisError) as ctx:
            await synthesize(FakeSession(), "dummy-key", "你好", DEFAULT_VOICE, 1.0)
        self.assertEqual(str(ctx.exception), "invalid_audio")
        self.assertNotIn("SECRET-LINE", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    async def test_early_close_exits_http_context(self):
        closed = False

        class FakeResponse:
            status = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                nonlocal closed
                closed = True
                return False

            @property
            def content(self):
                return lines(AUDIO, AUDIO2, END)

        class FakeSession:
            def post(self, *args, **kwargs):
                return FakeResponse()

        stream = synthesize_stream(FakeSession(), "dummy-key", "你好", DEFAULT_VOICE, 1.0)
        self.assertEqual(await anext(stream), b"abc")
        self.assertFalse(closed)
        await stream.aclose()
        self.assertTrue(closed)
