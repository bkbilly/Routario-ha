from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_UPDATE
from .device_tracker import _device_info

# Known boolean sensor keys → device class
_BINARY_HINTS: dict[str, BinarySensorDeviceClass | None] = {
    "charging":      BinarySensorDeviceClass.BATTERY_CHARGING,
    "door":          BinarySensorDeviceClass.DOOR,
    "shock":         BinarySensorDeviceClass.VIBRATION,
    "alarm_active":  BinarySensorDeviceClass.SAFETY,
    "gps_signal_ok": BinarySensorDeviceClass.CONNECTIVITY,
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    binary_sensors: dict[str, dict[str, BinarySensorEntity]] = {}

    @callback
    def handle_update(imei: str, data: dict, is_new: bool) -> None:
        sensors_dict = data.get("sensors")
        if not isinstance(sensors_dict, dict):
            sensors_dict = {}

        if imei not in binary_sensors:
            entities = _create_static_binary_sensors(imei, data)
            for key, value in sensors_dict.items():
                if isinstance(value, bool):
                    entities.append(RoutarioDynamicBinarySensor(imei, key, data))
            binary_sensors[imei] = {e.unique_id: e for e in entities}
            async_add_entities(entities)
        else:
            for entity in binary_sensors[imei].values():
                entity.handle_update(data)
            # Discover new boolean sensor keys
            new_entities = []
            for key, value in sensors_dict.items():
                if not isinstance(value, bool):
                    continue
                uid = f"{DOMAIN}_{imei}_binary_{key}"
                if uid not in binary_sensors[imei]:
                    e = RoutarioDynamicBinarySensor(imei, key, data)
                    binary_sensors[imei][uid] = e
                    new_entities.append(e)
            if new_entities:
                async_add_entities(new_entities)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_UPDATE.format(entry_id=entry.entry_id), handle_update
        )
    )


def _create_static_binary_sensors(imei: str, data: dict) -> list[BinarySensorEntity]:
    return [
        RoutarioStaticBinarySensor(
            imei, data, "ignition", "Ignition", BinarySensorDeviceClass.POWER
        ),
        RoutarioMovingSensor(imei, data),
    ]


class RoutarioStaticBinarySensor(BinarySensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, imei: str, data: dict, key: str, label: str, device_class) -> None:
        self._imei = imei
        self._key = key
        self._data = data
        self._attr_unique_id = f"{DOMAIN}_{imei}_binary_{key}"
        self._attr_name = label
        self._attr_device_class = device_class
        self._attr_device_info = _device_info(imei, data)

    @property
    def is_on(self) -> bool | None:
        return self._data.get(self._key)

    @callback
    def handle_update(self, data: dict) -> None:
        self._data = data
        self.async_write_ha_state()


class RoutarioMovingSensor(BinarySensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.MOTION
    _attr_name = "Moving"

    def __init__(self, imei: str, data: dict) -> None:
        self._imei = imei
        self._data = data
        self._attr_unique_id = f"{DOMAIN}_{imei}_binary_moving"
        self._attr_device_info = _device_info(imei, data)

    @property
    def is_on(self) -> bool:
        return (self._data.get("speed") or 0) > 0

    @callback
    def handle_update(self, data: dict) -> None:
        self._data = data
        self.async_write_ha_state()


class RoutarioDynamicBinarySensor(BinarySensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, imei: str, key: str, data: dict) -> None:
        self._imei = imei
        self._key = key
        self._data = data
        label = key.replace("_", " ").title()
        self._attr_unique_id = f"{DOMAIN}_{imei}_binary_{key}"
        self._attr_name = label
        self._attr_device_class = _BINARY_HINTS.get(key)
        self._attr_device_info = _device_info(imei, data)

    @property
    def is_on(self) -> bool | None:
        sensors = self._data.get("sensors")
        if isinstance(sensors, dict):
            return sensors.get(self._key)
        return None

    @callback
    def handle_update(self, data: dict) -> None:
        self._data = data
        self.async_write_ha_state()
