"""Doubao Seed-TTS 3.0 JSONL streaming client."""
import base64
import json
import math
from uuid import uuid4

import aiohttp

DOMAIN = "doubao_tts3"
API_URL_TEMPLATE = "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice}/streaming"
FINAL_REASON_CLOSED = "TTS_STREAM_FINAL_REASON_CLOSED"
TOTAL_TIMEOUT = 45.0
MIN_FALLBACK_TIMEOUT = 5.0
SAFE_ERRORS = frozenset({
    "invalid_input",
    "invalid_auth",
    "not_granted",
    "rate_limit",
    "cannot_connect",
    "service_error",
    "invalid_audio",
})
FALLBACK_ERRORS = frozenset({"cannot_connect", "service_error", "invalid_audio"})
VOICES = {
    "multi_female_tuanzi_v3_uranus_bigtts": "团子",
    "multi_female_zhixingnv_v3_uranus_bigtts": "知性女声",
    "multi_female_wenrouxiaoya_v3_uranus_bigtts": "温柔小雅",
    "multi_female_wenroushunv_v3_uranus_bigtts": "温柔淑女",
    "multi_male_taocheng_v3_uranus_bigtts": "小天",
    "multi_male_m191_v3_uranus_bigtts": "云舟",
    "multi_male_youyoujunzi_v3_uranus_bigtts": "悠悠君子",
    "multi_male_yangguangqingnian_v3_uranus_bigtts": "阳光青年",
}
DEFAULT_VOICE = next(iter(VOICES))


class SynthesisError(Exception):
    """Safe error category, never include input or upstream response."""


def safe_error_code(err):
    """Return a known safe error category string."""
    code = str(err)
    return code if code in SAFE_ERRORS else "service_error"


def build_request(text, voice, speed):
    """Validate synthesis parameters and build the HTTP request URL and body."""
    if (
        not isinstance(text, str)
        or not text.strip()
        or voice not in VOICES
        or isinstance(speed, bool)
        or not isinstance(speed, (int, float))
        or not math.isfinite(speed)
        or not 0.5 <= speed <= 2
    ):
        raise SynthesisError("invalid_input")
    url = API_URL_TEMPLATE.format(voice=voice)
    body = {
        "model_id": "doubao-seed-tts-3.0",
        "language_code": "zh",
        "text": text,
        "output_format": {"format": "mp3", "sample_rate": 24000, "bit_rate": 64000},
        "voice_settings": {"speed": float(speed)},
    }
    return url, body


async def iter_audio_stream(lines):
    """Yield decoded non-empty MP3 chunks from a Doubao JSONL stream."""
    emitted = False
    async for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except (UnicodeDecodeError, ValueError):
            raise SynthesisError("invalid_audio") from None
        if not isinstance(item, dict):
            raise SynthesisError("invalid_audio")
        event = item.get("event")
        if event == "error":
            raise SynthesisError("service_error")
        if event == "audio":
            chunk = item.get("audio")
            if not isinstance(chunk, str):
                raise SynthesisError("invalid_audio")
            try:
                data = base64.b64decode(chunk, validate=True)
            except (ValueError, TypeError):
                raise SynthesisError("invalid_audio") from None
            if data:
                emitted = True
                yield data
            continue
        if event == "final":
            if emitted and item.get("reason") == FINAL_REASON_CLOSED:
                return
            raise SynthesisError("invalid_audio")
    raise SynthesisError("invalid_audio")


async def decode_stream(lines):
    """Collect and validate a complete audio payload from a JSONL stream."""
    result = bytearray()
    async for chunk in iter_audio_stream(lines):
        result.extend(chunk)
    return bytes(result)


async def synthesize_stream(session, key, text, voice, speed, *, timeout=TOTAL_TIMEOUT):
    """Stream MP3 chunks directly from Doubao Seed-TTS 3.0."""
    url, body = build_request(text, voice, speed)
    if not isinstance(key, str) or not key.strip():
        raise SynthesisError("invalid_auth")
    headers = {"X-Api-Key": key, "X-Request-Id": str(uuid4())}
    try:
        async with session.post(
            url, headers=headers, json=body, allow_redirects=False,
            timeout=aiohttp.ClientTimeout(total=timeout), read_bufsize=1024 * 1024,
        ) as response:
            if response.status != 200:
                raise SynthesisError({
                    401: "invalid_auth", 403: "not_granted", 429: "rate_limit",
                }.get(response.status, "service_error"))
            async for chunk in iter_audio_stream(response.content):
                yield chunk
    except SynthesisError:
        raise
    except (TimeoutError, aiohttp.ClientError):
        raise SynthesisError("cannot_connect") from None
    except ValueError:
        raise SynthesisError("invalid_audio") from None


async def synthesize(session, key, text, voice, speed, *, timeout=TOTAL_TIMEOUT):
    """Synthesize a full MP3 payload (used for config validation and fallback)."""
    result = bytearray()
    async for chunk in synthesize_stream(
        session, key, text, voice, speed, timeout=timeout
    ):
        result.extend(chunk)
    return bytes(result)
