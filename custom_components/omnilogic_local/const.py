"""Constants for the OmniLogic Local integration."""

from datetime import timedelta
from typing import Final

from pyomnilogic_local.omnitypes import OmniType

DOMAIN: Final[str] = "omnilogic_local"
KEY_COORDINATOR: Final[str] = "coordinator"

SCAN_INTERVAL = timedelta(seconds=10)
UPDATE_DELAY_SECONDS: Final[float] = 1.5
# Chlorinator diagnostics are a separate request per cell and change slowly, so they are polled less often than the telemetry
CHLORINATOR_DIAGNOSTICS_SCAN_INTERVAL = timedelta(seconds=60)

# According to Hayward docs, the backyard always has a system id of 0
BACKYARD_SYSTEM_ID: Final[int] = 0

MANUFACTURER: Final[str] = "Hayward"

PUMP_SPEEDS: Final[list[str]] = ["low", "medium", "high"]

OMNI_TO_HASS_TYPES: dict[str, str] = {
    OmniType.BACKYARD: "device",
    OmniType.BOW: "device",
    OmniType.BOW_MSP: "device",
    OmniType.CHLORINATOR: "switch",
    OmniType.CHLORINATOR_EQUIP: "switch",
    OmniType.CSAD: "sensor",
    OmniType.CL_LIGHT: "light",
    OmniType.FILTER: "switch",
    OmniType.HEATER: "water_heater",
    OmniType.HEATER_EQUIP: "water_heater",
    OmniType.PUMP: "switch",
    OmniType.RELAY: "switch",
    OmniType.SENSOR: "sensor",
    OmniType.VALVE_ACTUATOR: "switch",
    OmniType.VIRT_HEATER: "water_heater",
}

SUGGESTED_AREA: Final[str] = "Backyard"
