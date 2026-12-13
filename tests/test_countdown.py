"""run_for against real pyomnilogic_local equipment (simulated controller) and the real switch entities."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

os.environ["PYOMNILOGIC_SIMULATION_DATA"] = str(Path(__file__).parent / "fixtures" / "sim-issue-60.json")

from pyomnilogic_local import OmniLogic, OmniLogicConfig  # noqa: E402

from custom_components.omnilogic_local import switch as sw  # noqa: E402


@pytest.fixture
async def omni() -> OmniLogic:
    o = OmniLogic(OmniLogicConfig(host="sim", warn_duplicate_equipment_names=False))
    await o.refresh()
    o._api.async_set_equipment = AsyncMock()
    return o


def make(cls, omni, equipment):
    coord = Mock()
    coord.omni = omni
    ent = cls(coordinator=coord, equipment=equipment)
    ent.entity_id = f"switch.test_{equipment.system_id}"
    return ent


def first(collection):
    return next(iter(collection.items()))[2]


async def test_pump_run_for_preset(omni):
    pump = first(omni.all_pumps)
    ent = make(sw.OmniLogicPumpSwitchEntity, omni, pump)
    await ent.async_run_for(timedelta(minutes=30), "medium")
    omni._api.async_set_equipment.assert_awaited_once_with(
        pool_id=pump.bow_id,
        equipment_id=pump.system_id,
        is_on=pump.medium_speed,
        is_countdown_timer=True,
        end_time_hours=0,
        end_time_minutes=30,
    )
    ends = ent.timer_ends_at
    assert ends is not None and abs((ends - dt_util.utcnow()) - timedelta(minutes=30)) < timedelta(seconds=5)
    assert ent.extra_state_attributes["timer_ends_at"] == ends.isoformat()
    ent.coordinator.do_next_refresh_after.assert_called_once()


async def test_filter_run_for_hours_and_default_speed(omni):
    flt = first(omni.all_filters)
    ent = make(sw.OmniLogicFilterSwitchEntity, omni, flt)
    await ent.async_run_for(timedelta(hours=1, minutes=45))
    kw = omni._api.async_set_equipment.await_args.kwargs
    assert (kw["end_time_hours"], kw["end_time_minutes"]) == (1, 45)
    assert flt.min_percent <= kw["is_on"] <= flt.max_percent
    assert "omni_why_on" in ent.extra_state_attributes and "timer_ends_at" in ent.extra_state_attributes


async def test_relay_run_for(omni):
    relay = next(r for _, _, r in omni.all_relays.items() if r.relay_type.name != "VALVE_ACTUATOR")
    ent = make(sw.OmniLogicRelaySwitchEntity, omni, relay)
    await ent.async_run_for(timedelta(seconds=89))  # rounds to 1 minute
    kw = omni._api.async_set_equipment.await_args.kwargs
    assert kw["is_on"] is True and kw["is_countdown_timer"] is True and kw["end_time_minutes"] == 1
    with pytest.raises(ServiceValidationError):
        await ent.async_run_for(timedelta(minutes=5), 50)  # relays have no speed


@pytest.mark.parametrize("duration", [timedelta(seconds=20), timedelta(hours=24)])
async def test_duration_limits(omni, duration):
    ent = make(sw.OmniLogicPumpSwitchEntity, omni, first(omni.all_pumps))
    with pytest.raises(ServiceValidationError):
        await ent.async_run_for(duration)
    omni._api.async_set_equipment.assert_not_awaited()


async def test_speed_out_of_range(omni):
    pump = first(omni.all_pumps)
    ent = make(sw.OmniLogicPumpSwitchEntity, omni, pump)
    if pump.min_percent > 0:
        with pytest.raises(ServiceValidationError):
            await ent.async_run_for(timedelta(minutes=5), pump.min_percent - 1)


async def test_turn_off_clears_timer(omni):
    pump = first(omni.all_pumps)
    ent = make(sw.OmniLogicPumpSwitchEntity, omni, pump)
    await ent.async_run_for(timedelta(minutes=10))
    assert ent.timer_ends_at is not None
    with patch.object(type(pump), "turn_off", AsyncMock()):
        await ent.async_turn_off()
    assert ent.timer_ends_at is None


async def test_timer_ends_at_expires_and_off_after_grace(omni):
    pump = first(omni.all_pumps)
    ent = make(sw.OmniLogicPumpSwitchEntity, omni, pump)
    await ent.async_run_for(timedelta(minutes=10))
    start = dt_util.utcnow()
    with patch.object(type(ent), "is_on", property(lambda s: False)):
        with patch("custom_components.omnilogic_local.countdown.dt_util.utcnow", return_value=start + timedelta(seconds=30)):
            assert ent.timer_ends_at is not None  # off but inside the grace period
        with patch("custom_components.omnilogic_local.countdown.dt_util.utcnow", return_value=start + timedelta(minutes=2)):
            assert ent.timer_ends_at is None  # cut short by something else
    with patch("custom_components.omnilogic_local.countdown.dt_util.utcnow", return_value=start + timedelta(minutes=11)):
        assert ent.timer_ends_at is None  # ran out


async def test_unsupported_switch_errors(omni):
    # Chlorinator, schedule, group and spillover switches inherit the base fallback.
    for cls in (sw.OmniLogicChlorinatorSwitchEntity, sw.OmniLogicScheduleSwitchEntity, sw.OmniLogicGroupSwitchEntity):
        assert cls.async_run_for is sw.OmniLogicSwitchEntity.async_run_for
    with pytest.raises(ServiceValidationError):
        await sw.OmniLogicSwitchEntity.async_run_for(Mock(entity_id="switch.chlorinator"), timedelta(minutes=5))
    with pytest.raises(ServiceValidationError):
        await sw.OmniLogicSpilloverSwitchEntity.async_run_for(Mock(entity_id="switch.spillover"), timedelta(minutes=5))
    omni._api.async_set_equipment.assert_not_awaited()


def test_is_on_not_shadowed():
    for cls in (sw.OmniLogicRelaySwitchEntity, sw.OmniLogicPumpSwitchEntity, sw.OmniLogicFilterSwitchEntity):
        assert cls.is_on is sw.OmniLogicSwitchEntity.is_on
