from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    DEGREE,
    EntityCategory,
    UnitOfLength,
    UnitOfSpeed,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_UPDATE
from .device_tracker import _device_info

# Known sensor keys → (device_class, unit, state_class, entity_category)
_SENSOR_HINTS: dict[str, tuple] = {
    "battery_voltage": (SensorDeviceClass.VOLTAGE,         "V",   SensorStateClass.MEASUREMENT, EntityCategory.DIAGNOSTIC),
    "battery_pct":     (SensorDeviceClass.BATTERY,         "%",   SensorStateClass.MEASUREMENT, EntityCategory.DIAGNOSTIC),
    "gsm_signal":      (SensorDeviceClass.SIGNAL_STRENGTH, "dBm", SensorStateClass.MEASUREMENT, EntityCategory.DIAGNOSTIC),
    "temperature":     (SensorDeviceClass.TEMPERATURE,     "°C",  SensorStateClass.MEASUREMENT, None),
    "fuel_level":      (None,                              "%",   SensorStateClass.MEASUREMENT, None),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    sensors: dict[str, dict[str, SensorEntity]] = {}  # imei -> {unique_id: entity}

    @callback
    def handle_update(imei: str, data: dict, is_new: bool) -> None:
        sensors_dict = data.get("sensors")
        if not isinstance(sensors_dict, dict):
            sensors_dict = {}

        if imei not in sensors:
            entities = _create_static_sensors(imei, data)
            for key, value in sensors_dict.items():
                if not isinstance(value, bool):
                    entities.append(RoutarioDynamicSensor(imei, key, data))
            sensors[imei] = {e.unique_id: e for e in entities}
            async_add_entities(entities)
        else:
            for entity in sensors[imei].values():
                entity.handle_update(data)
            # Discover new numeric/string sensor keys
            new_entities = []
            for key, value in sensors_dict.items():
                if isinstance(value, bool):
                    continue
                uid = f"{DOMAIN}_{imei}_sensor_{key}"
                if uid not in sensors[imei]:
                    e = RoutarioDynamicSensor(imei, key, data)
                    sensors[imei][uid] = e
                    new_entities.append(e)
            if new_entities:
                async_add_entities(new_entities)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_UPDATE.format(entry_id=entry.entry_id), handle_update
        )
    )


def _create_static_sensors(imei: str, data: dict) -> list[SensorEntity]:
    return [
        RoutarioStaticSensor(
            imei, data, "speed", "Speed",
            SensorDeviceClass.SPEED, UnitOfSpeed.KILOMETERS_PER_HOUR,
            SensorStateClass.MEASUREMENT, None,
        ),
        RoutarioStaticSensor(
            imei, data, "course", "Course",
            None, DEGREE,
            SensorStateClass.MEASUREMENT, EntityCategory.DIAGNOSTIC,
        ),
        RoutarioStaticSensor(
            imei, data, "altitude", "Altitude",
            None, UnitOfLength.METERS,
            SensorStateClass.MEASUREMENT, EntityCategory.DIAGNOSTIC,
        ),
        RoutarioStaticSensor(
            imei, data, "satellites", "Satellites",
            None, None,
            SensorStateClass.MEASUREMENT, EntityCategory.DIAGNOSTIC,
        ),
        RoutarioLastSeenSensor(imei, data),
    ]


class RoutarioStaticSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(
        self,
        imei: str,
        data: dict,
        key: str,
        label: str,
        device_class,
        unit,
        state_class,
        entity_category,
    ) -> None:
        self._imei = imei
        self._key = key
        self._data = data
        self._attr_unique_id = f"{DOMAIN}_{imei}_sensor_{key}"
        self._attr_name = label
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        self._attr_state_class = state_class
        self._attr_entity_category = entity_category
        self._attr_device_info = _device_info(imei, data)

    @property
    def native_value(self):
        return self._data.get(self._key)

    @callback
    def handle_update(self, data: dict) -> None:
        self._data = data
        if self.hass is not None:
            self.async_write_ha_state()


def _parse_iso_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


class RoutarioLastSeenSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, imei: str, data: dict) -> None:
        self._imei = imei
        self._data = data
        self._attr_unique_id = f"{DOMAIN}_{imei}_last_seen"
        self._attr_name = "Last Seen"
        self._attr_device_info = _device_info(imei, data)

    @property
    def native_value(self) -> datetime | None:
        return _parse_iso_datetime(self._data.get("timestamp"))

    @callback
    def handle_update(self, data: dict) -> None:
        self._data = data
        if self.hass is not None:
            self.async_write_ha_state()


class RoutarioDynamicSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, imei: str, key: str, data: dict) -> None:
        self._imei = imei
        self._key = key
        self._data = data
        label = key.replace("_", " ").title()
        initial_val = (data.get("sensors") or {}).get(key)
        if key in _SENSOR_HINTS:
            hints = _SENSOR_HINTS[key]
        elif isinstance(initial_val, str):
            if _parse_iso_datetime(initial_val) is not None:
                hints = (SensorDeviceClass.TIMESTAMP, None, None, EntityCategory.DIAGNOSTIC)
            else:
                hints = (None, None, None, None)
        else:
            hints = (None, None, SensorStateClass.MEASUREMENT, None)
        self._attr_unique_id = f"{DOMAIN}_{imei}_sensor_{key}"
        self._attr_name = label
        self._attr_device_class = hints[0]
        self._attr_native_unit_of_measurement = hints[1]
        self._attr_state_class = hints[2]
        self._attr_entity_category = hints[3]
        self._attr_device_info = _device_info(imei, data)

    @property
    def native_value(self):
        sensors = self._data.get("sensors")
        if not isinstance(sensors, dict):
            return None
        val = sensors.get(self._key)
        if self._attr_device_class == SensorDeviceClass.TIMESTAMP:
            return _parse_iso_datetime(val)
        return val

    @callback
    def handle_update(self, data: dict) -> None:
        self._data = data
        if self.hass is not None:
            self.async_write_ha_state()
