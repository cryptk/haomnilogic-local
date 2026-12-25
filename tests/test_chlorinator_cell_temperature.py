"""Cell temperature sensor and the diagnostics coordinator behind it."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import frame
from pyomnilogic_local.models import ChlorinatorMeasurement

from custom_components.omnilogic_local.coordinator import OmniLogicChlorinatorDiagnosticsCoordinator
from custom_components.omnilogic_local.sensor import OmniLogicChlorinatorCellTemperatureSensorEntity

POOL_CELL = 28
SPA_CELL = 29


def measurement(cell_id: int, high: int, low: int) -> ChlorinatorMeasurement:
    values = {"PoolID": 1, "ChlorID": cell_id, "CellTempHighByte": high, "CellTempLowByte": low}
    params = "".join(f'<Parameter name="{name}" dataType="int">{value}</Parameter>' for name, value in values.items())
    return ChlorinatorMeasurement.load_xml(f"<Response><Name>GetCHLORMeasurementRsp</Name><Parameters>{params}</Parameters></Response>")


def make_cell(bow_id: int, system_id: int) -> Mock:
    cell = Mock(bow_id=bow_id, system_id=system_id)
    cell.name = "Chlorinator1"
    cell._omni.backyard.is_ready = True
    return cell


@pytest.fixture
async def setup(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    frame.async_setup(hass)
    omni = Mock()
    omni._api.async_get_chlorinator_measurement = AsyncMock()
    cells = [make_cell(1, POOL_CELL), make_cell(2, SPA_CELL)]
    diagnostics = OmniLogicChlorinatorDiagnosticsCoordinator(hass, Mock(pref_disable_polling=False), omni, cells)
    coordinator = Mock(omni=omni, last_update_success=True)
    sensors = [OmniLogicChlorinatorCellTemperatureSensorEntity(coordinator, cell, diagnostics) for cell in cells]
    yield omni._api.async_get_chlorinator_measurement, diagnostics, sensors
    await diagnostics.async_shutdown()
    await hass.async_stop(force=True)


async def test_unavailable_until_first_measurement(setup):
    _, _, (pool, _) = setup
    assert not pool.available
    assert pool.native_value is None


async def test_reads_each_cell_and_ignores_a_cell_that_is_off(setup):
    request, diagnostics, (pool, spa) = setup
    request.side_effect = [measurement(POOL_CELL, 2, 196), measurement(SPA_CELL, 0, 0)]
    await diagnostics.async_refresh()

    assert [call.kwargs for call in request.await_args_list] == [
        {"pool_id": 1, "chlorinator_id": POOL_CELL},
        {"pool_id": 2, "chlorinator_id": SPA_CELL},
    ]
    assert pool.available
    assert pool.native_value == pytest.approx(44.8)
    assert pool.name == "Chlorinator1 Cell Temperature"
    assert spa.available
    assert spa.native_value is None


async def test_invalid_reading_is_unknown(setup):
    request, diagnostics, (pool, _) = setup
    request.side_effect = [measurement(POOL_CELL, 255, 255), measurement(SPA_CELL, 0, 0)]
    await diagnostics.async_refresh()
    assert pool.available
    assert pool.native_value is None


async def test_failed_request_makes_only_the_diagnostics_unavailable(setup):
    request, diagnostics, (pool, _) = setup
    request.side_effect = [measurement(POOL_CELL, 2, 196), measurement(SPA_CELL, 0, 0)]
    await diagnostics.async_refresh()
    request.side_effect = TimeoutError
    await diagnostics.async_refresh()
    assert not pool.available
    assert pool.coordinator.last_update_success
