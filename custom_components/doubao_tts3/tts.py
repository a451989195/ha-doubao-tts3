"""Home Assistant TTS entity."""
import logging

from homeassistant.components.tts import TextToSpeechEntity, Voice
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DEFAULT_VOICE, VOICES, SynthesisError, synthesize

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

    async def async_get_tts_audio(self, message, language, options):
        params = {**self.default_options, **(options or {})}
        try:
            audio = await synthesize(
                async_get_clientsession(self.hass), self.entry.data["api_key"],
                message, params["voice"], float(params["speed"]),
            )
        except (SynthesisError, TypeError, ValueError) as err:
            _LOGGER.error("Doubao TTS 3.0: %s", err if isinstance(err, SynthesisError) else "invalid_input")
            return None, None
        return "mp3", audio
