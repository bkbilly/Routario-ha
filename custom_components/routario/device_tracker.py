from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_UPDATE


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    trackers: dict[str, RoutarioTracker] = {}

    @callback
    def handle_update(imei: str, data: dict, is_new: bool) -> None:
        if is_new:
            entity = RoutarioTracker(imei, data)
            trackers[imei] = entity
            async_add_entities([entity])
        elif imei in trackers:
            trackers[imei].handle_update(data)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_UPDATE.format(entry_id=entry.entry_id), handle_update
        )
    )


class RoutarioTracker(TrackerEntity):
    _attr_should_poll = False
    _attr_source_type = SourceType.GPS

    def __init__(self, imei: str, data: dict) -> None:
        self._imei = imei
        self._data = data
        self._attr_unique_id = f"{DOMAIN}_{imei}_tracker"
        self._attr_name = data.get("device_name", imei)
        self._attr_device_info = _device_info(imei, data)

    @property
    def latitude(self) -> float | None:
        return self._data.get("latitude")

    @property
    def longitude(self) -> float | None:
        return self._data.get("longitude")

    @property
    def location_accuracy(self) -> int:
        sats = self._data.get("satellites") or 0
        if sats >= 8:
            return 10
        if sats >= 5:
            return 20
        return 50

    @callback
    def handle_update(self, data: dict) -> None:
        self._data = data
        self.async_write_ha_state()


def _device_info(imei: str, data: dict) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, imei)},
        name=data.get("device_name", imei),
        manufacturer="Routario",
        model=data.get("vehicle_type") or "GPS Tracker",
        serial_number=imei,
    )
