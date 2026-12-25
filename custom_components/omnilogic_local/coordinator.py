"""Example integration using DataUpdateCoordinator."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CHLORINATOR_DIAGNOSTICS_SCAN_INTERVAL, SCAN_INTERVAL, UPDATE_DELAY_SECONDS

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from pyomnilogic_local import ChlorinatorEquipment, OmniLogic
    from pyomnilogic_local.models import ChlorinatorMeasurement

_LOGGER = logging.getLogger(__name__)


class OmniLogicCoordinator(DataUpdateCoordinator[None]):
    """Hayward OmniLogic API coordinator."""

    omni: OmniLogic
    # The underlying library stores all of the data and abstracts it via an access layer
    # We don't need to store the data inside of the coordinator
    data: None

    failure_counts: dict[str, int] = {}

    def __init__(self, hass: HomeAssistant, omni: OmniLogic) -> None:
        """Initialize my coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            # Name of the data. For logging purposes.
            name="OmniLogic",
            # Polling interval. Will only be polled if there are subscribers.
            update_interval=SCAN_INTERVAL,
        )
        self.omni = omni

    async def _async_update_data(self) -> None:
        """Update data via library."""
        try:
            # This ensures that telemetry is updated on every refresh
            # The MSP Config will be refreshed if the stored config checksum doesn't match the
            # config checksum in the telemetry.
            await self.omni.refresh(force_telemetry=True)
        except Exception as err:
            err_name = type(err).__name__
            self.failure_counts[err_name] = self.failure_counts.get(err_name, 0) + 1
            raise UpdateFailed("Failed to update data from OmniLogic") from err

    def do_next_refresh_after(self, delay: float = UPDATE_DELAY_SECONDS) -> None:
        """Delay the next refresh by a given number of seconds."""

        _LOGGER.debug("Performing next refresh in %s seconds", delay)

        self._retry_after = delay
        self._schedule_refresh()


class OmniLogicChlorinatorDiagnosticsCoordinator(DataUpdateCoordinator[dict[int, "ChlorinatorMeasurement"]]):
    """Polls the diagnostics of physical chlorinator cells, keyed by the system ID of the cell.

    These values are not part of the telemetry. They have their own coordinator so that a controller which does not answer the
    diagnostics request only affects the diagnostic sensors, not every entity.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, omni: OmniLogic, cells: list[ChlorinatorEquipment]) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="OmniLogic chlorinator diagnostics",
            update_interval=CHLORINATOR_DIAGNOSTICS_SCAN_INTERVAL,
        )
        self.omni = omni
        self._cell_ids = [(cell.bow_id, cell.system_id) for cell in cells if cell.bow_id is not None and cell.system_id is not None]

    async def _async_update_data(self) -> dict[int, ChlorinatorMeasurement]:
        """Fetch the measurements one cell at a time, to go easy on the controller."""
        try:
            return {
                cell_id: await self.omni._api.async_get_chlorinator_measurement(pool_id=bow_id, chlorinator_id=cell_id)
                for bow_id, cell_id in self._cell_ids
            }
        except Exception as err:
            raise UpdateFailed(f"Failed to get chlorinator diagnostics from OmniLogic: {err}") from err
