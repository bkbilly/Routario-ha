from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.components.webhook import async_register, async_unregister
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DOMAIN, PLATFORMS, SIGNAL_UPDATE, EVENT_ALERT

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {"known_imeies": set()}

    async def handle_webhook(hass, webhook_id, request):
        try:
            data = await request.json()
        except Exception:
            _LOGGER.warning("Routario: failed to parse webhook payload")
            return

        imei = data.get("imei")
        if not imei:
            _LOGGER.warning("Routario: webhook payload missing 'imei'")
            return

        if data.get("event") == "alert":
            hass.bus.async_fire(EVENT_ALERT, {
                "imei":         imei,
                "device_id":    data.get("device_id"),
                "device_name":  data.get("device_name"),
                "alert_type":   data.get("alert_type"),
                "severity":     data.get("severity"),
                "message":      data.get("message"),
                "latitude":     data.get("latitude"),
                "longitude":    data.get("longitude"),
                "timestamp":    data.get("timestamp"),
                "metadata":     data.get("metadata", {}),
            })
            _LOGGER.debug("Routario: alert event fired — %s: %s", data.get("alert_type"), data.get("message"))
            return

        store = hass.data[DOMAIN][entry.entry_id]
        is_new = imei not in store["known_imeies"]
        if is_new:
            store["known_imeies"].add(imei)
            _LOGGER.info("Routario: new device seen — %s (%s)", data.get("device_name", imei), imei)

        async_dispatcher_send(
            hass,
            SIGNAL_UPDATE.format(entry_id=entry.entry_id),
            imei, data, is_new,
        )

    async_register(hass, DOMAIN, "Routario", entry.data["webhook_id"], handle_webhook)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    async_unregister(hass, entry.data["webhook_id"])
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
        return True
    return False
