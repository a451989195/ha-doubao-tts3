"""Configure an API key, voice and playback rate."""
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import DEFAULT_VOICE, DOMAIN, VOICES, SynthesisError, synthesize


def schema(options, *, with_key=False):
    fields = {}
    if with_key:
        fields[vol.Required("api_key")] = TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    fields[vol.Required("voice", default=options.get("voice", DEFAULT_VOICE))] = vol.In(VOICES)
    fields[vol.Required("speed", default=options.get("speed", 1.0))] = vol.All(
        vol.Coerce(float), vol.Range(min=0.5, max=2.0)
    )
    return vol.Schema(fields)


class DoubaoFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SettingsFlow()

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors = {}
        if user_input is not None:
            key = user_input["api_key"].strip()
            options = {k: user_input[k] for k in ("voice", "speed")}
            try:
                await synthesize(async_get_clientsession(self.hass), key, "你好", **options)
            except SynthesisError as err:
                errors["base"] = str(err)
            else:
                return self.async_create_entry(
                    title="Doubao TTS 3.0", data={"api_key": key}, options=options
                )
        return self.async_show_form(
            step_id="user", data_schema=schema(user_input or {}, with_key=True), errors=errors
        )


class SettingsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=schema(self.config_entry.options))
