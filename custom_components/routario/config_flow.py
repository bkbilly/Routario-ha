from __future__ import annotations

import uuid
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components.webhook import async_generate_url

from .const import DOMAIN


class RoutarioConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if not hasattr(self, "_webhook_id"):
            self._webhook_id = uuid.uuid4().hex

        if user_input is not None:
            await self.async_set_unique_id(self._webhook_id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title="Routario",
                data={"webhook_id": self._webhook_id},
            )

        try:
            webhook_url = async_generate_url(self.hass, self._webhook_id)
        except Exception:
            webhook_url = f"<your-ha-url>/api/webhook/{self._webhook_id}"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({}),
            description_placeholders={"webhook_url": webhook_url},
        )
