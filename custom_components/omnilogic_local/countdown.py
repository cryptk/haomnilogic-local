"""Countdown timers run by the OmniLogic controller itself.

The local API's SetUIEquipmentCmd carries the same one-off countdown timer the
Hayward app uses: with IsCountDownTimer set, EndTimeHours/EndTimeMinutes are a
duration, and the controller turns the equipment off when it runs out, even if
Home Assistant or the network is gone by then.

Behaviour observed on firmware V5.2 (cryptk/haomnilogic-local#276):
- Resending a timer replaces the remaining time, it does not add to it.
- The last command wins: a timer from the app replaces ours and vice versa.
- The controller does not report the remaining time to either side, so the
  expected end is tracked here and exposed as the `timer_ends_at` attribute.
- Starting a filter timer from idle primes the pump like any other start.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util
from pyomnilogic_local import Filter, Pump, Relay

from .const import PUMP_SPEEDS

if TYPE_CHECKING:
    from .coordinator import OmniLogicCoordinator

SERVICE_RUN_FOR: Final[str] = "run_for"
ATTR_DURATION: Final[str] = "duration"
ATTR_SPEED: Final[str] = "speed"
ATTR_TIMER_ENDS_AT: Final[str] = "timer_ends_at"

# EndTimeHours/EndTimeMinutes are clock-style fields, so 23:59 is the longest timer.
MAX_DURATION: Final[timedelta] = timedelta(hours=23, minutes=59)
# After this long, an entity that reads off is taken to mean the timer was cut short
# (app, schedule, other body of water) rather than telemetry not having caught up yet.
OFF_GRACE: Final[timedelta] = timedelta(seconds=60)

# Keys are voluptuous markers; HA 2026.12 types schemas as probatio but still accepts these.
RUN_FOR_SCHEMA: Final[dict[Any, Any]] = {
    vol.Required(ATTR_DURATION): vol.All(cv.time_period, cv.positive_timedelta),
    vol.Optional(ATTR_SPEED): vol.Any(vol.In(PUMP_SPEEDS), vol.All(vol.Coerce(int), vol.Range(min=0, max=100))),
}


def duration_to_fields(duration: timedelta) -> tuple[int, int]:
    """Round a duration to whole minutes (at least 1) and split it into (hours, minutes)."""
    minutes = round(duration.total_seconds() / 60)
    if minutes < 1:
        msg = "The countdown timer must be at least 1 minute"
        raise ServiceValidationError(msg)
    if minutes > MAX_DURATION.total_seconds() / 60:
        msg = "The countdown timer can be at most 23 hours 59 minutes"
        raise ServiceValidationError(msg)
    return divmod(minutes, 60)


def resolve_on_value(equipment: Relay | Pump | Filter, speed: str | int | None) -> int | bool:
    """Return the isOn value to send: True for a relay, a speed percentage for a pump or filter."""
    if isinstance(equipment, Relay):
        if speed is not None:
            msg = "speed only applies to pumps and filters"
            raise ServiceValidationError(msg)
        return True

    match speed:
        case None:
            # Same choice as turn_on: the last speed if it is valid, else full speed.
            if equipment.min_percent <= equipment.last_speed <= equipment.max_percent:
                return equipment.last_speed
            return equipment.max_percent
        case "low":
            return equipment.low_speed
        case "medium":
            return equipment.medium_speed
        case "high":
            return equipment.high_speed
        case int():
            if not equipment.min_percent <= speed <= equipment.max_percent:
                msg = f"Speed {speed} is outside the range {equipment.min_percent}-{equipment.max_percent}"
                raise ServiceValidationError(msg)
            return speed
    msg = f"Unsupported speed: {speed}"
    raise ServiceValidationError(msg)


class CountdownTimerMixin[E: Relay | Pump | Filter]:
    """Adds the run_for service and the timer_ends_at attribute to a switch entity."""

    equipment: E
    coordinator: OmniLogicCoordinator
    bow_id: int | None
    system_id: int | None
    _timer_started_at: datetime | None = None
    _timer_ends_at: datetime | None = None

    if TYPE_CHECKING:
        # Provided by the switch entity this is mixed into; declared for type checking only
        # so the mixin can never shadow the real property.
        @property
        def is_on(self) -> bool | None: ...

    async def async_run_for(self, duration: timedelta, speed: str | int | None = None) -> None:
        """Turn on with a countdown timer kept by the controller."""
        if self.bow_id is None or self.system_id is None:
            msg = "This equipment has no body of water or system id"
            raise HomeAssistantError(msg)
        if not self.equipment.is_ready:
            msg = "The equipment is not ready to accept commands"
            raise HomeAssistantError(msg)

        hours, minutes = duration_to_fields(duration)
        is_on = resolve_on_value(self.equipment, speed)

        await self.equipment._api.async_set_equipment(
            pool_id=self.bow_id,
            equipment_id=self.system_id,
            is_on=is_on,
            is_countdown_timer=True,
            end_time_hours=hours,
            end_time_minutes=minutes,
        )
        now = dt_util.utcnow()
        self._timer_started_at = now
        self._timer_ends_at = now + timedelta(hours=hours, minutes=minutes)
        self.equipment._omni._telemetry_dirty = True
        self.coordinator.do_next_refresh_after()

    def clear_countdown(self) -> None:
        """Forget the tracked timer; a plain on/off command replaces it on the controller."""
        self._timer_started_at = None
        self._timer_ends_at = None

    @property
    def timer_ends_at(self) -> datetime | None:
        """Expected end of the running timer, or None when there is none."""
        if self._timer_ends_at is None or self._timer_started_at is None:
            return None
        now = dt_util.utcnow()
        if now >= self._timer_ends_at:
            return None
        if not self.is_on and now - self._timer_started_at > OFF_GRACE:
            return None
        return self._timer_ends_at

    @property
    def _countdown_attributes(self) -> dict[str, Any]:
        ends_at = self.timer_ends_at
        return {ATTR_TIMER_ENDS_AT: ends_at.isoformat() if ends_at else None}
