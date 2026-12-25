"""Home Assistant TTS entity."""
import asyncio
import logging

from homeassistant.components.tts import (
    TTSAudioRequest,
    TTSAudioResponse,
    TextToSpeechEntity,
    Voice,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    DEFAULT_VOICE,
    FALLBACK_ERRORS,
    MIN_FALLBACK_TIMEOUT,
    TOTAL_TIMEOUT,
    VOICES,
    SynthesisError,
    build_request,
    safe_error_code,
    synthesize,
    synthesize_stream,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DoubaoTTS3(entry)])


class DoubaoTTS3(TextToSpeechEntity):
    _attr_name = "Doubao TTS 3"
    _attr_default_language = "zh"
    _attr_supported_languages = ["zh"]
    _attr_supported_options = ["voice", "speed"]

    def __init__(self, entry):
        self.entry = entry
        self._attr_unique_id = entry.entry_id

    @property
    def default_options(self):
        return {
            "voice": self.entry.options.get("voice", DEFAULT_VOICE),
            "speed": self.entry.options.get("speed", 1.0),
        }

    def async_get_supported_voices(self, language):
        return [Voice(voice_id=i, name=n) for i, n in VOICES.items()]

    def _resolve_params(self, message, options):
        params = {**self.default_options, **(options or {})}
        raw_speed = params.get("speed")
        if isinstance(raw_speed, bool):
            raise SynthesisError("invalid_input")
        speed = float(raw_speed)
        voice = params.get("voice")
        build_request(message, voice, speed)
        return voice, speed

    async def async_get_tts_audio(self, message, language, options):
        try:
            voice, speed = self._resolve_params(message, options)
            audio = await synthesize(
                async_get_clientsession(self.hass),
                self.entry.data.get("api_key"),
                message,
                voice,
                speed,
            )
        except (SynthesisError, TypeError, ValueError) as err:
            code = safe_error_code(err) if isinstance(err, SynthesisError) else "invalid_input"
            _LOGGER.error("Doubao TTS 3.0: %s", code)
            return None, None
        except Exception:
            _LOGGER.error("Doubao TTS 3.0: service_error")
            return None, None
        return "mp3", audio

    async def async_stream_tts_audio(self, request: TTSAudioRequest) -> TTSAudioResponse:
        """Stream MP3 chunks as they arrive, falling back once before first byte."""
        try:
            message = "".join([chunk async for chunk in request.message_gen])
            voice, speed = self._resolve_params(message, request.options)
        except (SynthesisError, TypeError, ValueError) as err:
            code = safe_error_code(err) if isinstance(err, SynthesisError) else "invalid_input"
            _LOGGER.error("Doubao TTS 3.0: %s", code)
            raise HomeAssistantError(f"Doubao TTS 3.0: {code}") from None
        except Exception:
            _LOGGER.error("Doubao TTS 3.0: service_error")
            raise HomeAssistantError("Doubao TTS 3.0: service_error") from None

        async def data_gen():
            session = async_get_clientsession(self.hass)
            key = self.entry.data.get("api_key")
            deadline = asyncio.get_running_loop().time() + TOTAL_TIMEOUT
            emitted = False
            fallback_code = None
            try:
                async for chunk in synthesize_stream(
                    session, key, message, voice, speed, timeout=TOTAL_TIMEOUT
                ):
                    emitted = True
                    yield chunk
                return
            except SynthesisError as err:
                code = safe_error_code(err)
                remaining = deadline - asyncio.get_running_loop().time()
                if emitted or code not in FALLBACK_ERRORS or remaining < MIN_FALLBACK_TIMEOUT:
                    _LOGGER.error("Doubao TTS 3.0: %s", code)
                    raise HomeAssistantError(f"Doubao TTS 3.0: {code}") from None
                fallback_code = code
            except Exception:
                remaining = deadline - asyncio.get_running_loop().time()
                if emitted or remaining < MIN_FALLBACK_TIMEOUT:
                    _LOGGER.error("Doubao TTS 3.0: service_error")
                    raise HomeAssistantError("Doubao TTS 3.0: service_error") from None
                fallback_code = "service_error"

            _LOGGER.warning(
                "Doubao TTS 3.0: stream %s before first byte, falling back to buffered synthesis",
                fallback_code,
            )
            try:
                audio = await synthesize(
                    session, key, message, voice, speed, timeout=remaining
                )
            except SynthesisError as err:
                code = safe_error_code(err)
                _LOGGER.error("Doubao TTS 3.0: %s", code)
                raise HomeAssistantError(f"Doubao TTS 3.0: {code}") from None
            except Exception:
                _LOGGER.error("Doubao TTS 3.0: service_error")
                raise HomeAssistantError("Doubao TTS 3.0: service_error") from None
            if not audio:
                _LOGGER.error("Doubao TTS 3.0: invalid_audio")
                raise HomeAssistantError("Doubao TTS 3.0: invalid_audio") from None
            yield audio

        return TTSAudioResponse("mp3", data_gen())
