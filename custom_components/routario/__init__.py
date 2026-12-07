from __future__ import annotations

import json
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
            data = json.loads(await request.text())
        except Exception:
            _LOGGER.warning("Routario: failed to parse webhook payload")
            return

        # Support single dict or list of dicts
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            items = [data]
        else:
            _LOGGER.warning("Routario: unexpected webhook payload format")
            return

        store = hass.data[DOMAIN][entry.entry_id]

        for item in items:
            if not isinstance(item, dict):
                continue

            imei_raw = item.get("imei")
            # If alert without imei, check if imei is in metadata or custom_attributes
            if not imei_raw and (item.get("event") == "alert" or "alert_type" in item):
                imei_raw = item.get("metadata", {}).get("imei") or item.get("custom_attributes", {}).get("imei")

            if not imei_raw:
                _LOGGER.warning("Routario: webhook payload missing 'imei'")
                continue

            imei = str(imei_raw)

            if item.get("event") == "alert" or "alert_type" in item:
                hass.bus.async_fire(EVENT_ALERT, {
                    "imei":         imei,
                    "device_id":    item.get("device_id"),
                    "device_name":  item.get("device_name"),
                    "alert_type":   item.get("alert_type"),
                    "severity":     item.get("severity"),
                    "message":      item.get("message"),
                    "latitude":     item.get("latitude"),
                    "longitude":    item.get("longitude"),
                    "timestamp":    item.get("timestamp"),
                    "metadata":     item.get("metadata", {}),
                })
                _LOGGER.debug("Routario: alert event fired — %s: %s", item.get("alert_type"), item.get("message"))
                continue

            is_new = imei not in store["known_imeies"]
            if is_new:
                store["known_imeies"].add(imei)
                _LOGGER.info("Routario: new device seen — %s (%s)", item.get("device_name", imei), imei)

            async_dispatcher_send(
                hass,
                SIGNAL_UPDATE.format(entry_id=entry.entry_id),
                imei, item, is_new,
            )

    # Forward entry setups first so platform listeners are connected before webhooks can arrive
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_register(hass, DOMAIN, "Routario", entry.data["webhook_id"], handle_webhook)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    async_unregister(hass, entry.data["webhook_id"])
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)
        return True
    return False


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    if entry.data.get("webhook_id"):
        try:
            async_unregister(hass, entry.data["webhook_id"])
        except ValueError:
            pass
