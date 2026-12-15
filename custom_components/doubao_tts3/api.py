"""Doubao Seed-TTS 3.0 JSONL streaming client."""
import base64
import json
from uuid import uuid4

import aiohttp

DOMAIN = "doubao_tts3"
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


async def decode_stream(lines):
    result = bytearray()
    async for line in lines:
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise SynthesisError("invalid_audio")
        event = item.get("event")
        if event == "error":
            raise SynthesisError("service_error")
        if event == "audio":
            chunk = item.get("audio")
            if not isinstance(chunk, str):
                raise SynthesisError("invalid_audio")
            result.extend(base64.b64decode(chunk, validate=True))
        if event == "final":
            if result and item.get("reason") == "TTS_STREAM_FINAL_REASON_CLOSED":
                return bytes(result)
            break
    raise SynthesisError("invalid_audio")


async def synthesize(session, key, text, voice, speed):
    if voice not in VOICES or not 0.5 <= speed <= 2 or not text.strip():
        raise SynthesisError("invalid_input")
    url = f"https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice}/streaming"
    body = {
        "model_id": "doubao-seed-tts-3.0",
        "language_code": "zh",
        "text": text,
        "output_format": {"format": "mp3", "sample_rate": 24000, "bit_rate": 64000},
        "voice_settings": {"speed": speed},
    }
    headers = {"X-Api-Key": key, "X-Request-Id": str(uuid4())}
    try:
        async with session.post(
            url, headers=headers, json=body, allow_redirects=False,
            timeout=aiohttp.ClientTimeout(total=45), read_bufsize=1024 * 1024,
        ) as response:
            if response.status != 200:
                raise SynthesisError({
                    401: "invalid_auth", 403: "not_granted", 429: "rate_limit",
                }.get(response.status, "service_error"))
            return await decode_stream(response.content)
    except (TimeoutError, aiohttp.ClientError):
        raise SynthesisError("cannot_connect") from None
    except ValueError:
        raise SynthesisError("invalid_audio") from None
