"""Exercise charging defaults, invalid values, reconfiguration and options."""
import asyncio
from datetime import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from custom_components.ev_and_battery_charger import config_flow as f


def valid():
    return {f.CONF_NAME: "EV", f.CONF_SOC_SENSOR: "sensor.soc", f.CONF_TARGET_SOC: 0,
            f.CONF_TARGET_TIME: "06:00", f.CONF_BATTERY_SIZE_KWH: 19.7,
            f.CONF_CHARGE_POWER_KW: 10.5, f.CONF_EFFICIENCY: 0.93,
            f.CONF_BUFFER_MINUTES: 0, f.CONF_FULL_CHARGE_EXTRA_MINUTES: 0,
            f.CONF_CALENDAR_ENTITY: "calendar.car"}


def test_values():
    data = valid()
    assert f._validate_input(data) == {}
    assert f._normalize_input(data)[f.CONF_TARGET_SOC] == 0
    assert f._normalize_input(data)[f.CONF_FULL_CHARGE_EXTRA_MINUTES] == 0
    assert f._calendar_entities(3) == []
    assert f._calendar_entities(["calendar.car", "", "calendar.car"]) == ["calendar.car"]
    assert f._normalize_time(time(1, 2)) == "01:02:00"
    assert f._normalize_time("1:2:3") == "01:02:03"
    assert f._normalize_time("bad") == "bad"
    assert f._validate_time(time(12))
    assert f._validate_time("01:02:03")
    assert not f._validate_time("25:00")
    assert not f._validate_time("12")
    assert f._validate_input({f.CONF_TARGET_SOURCE_PRIORITY: "bad"})[f.CONF_NAME] == "empty_name"
    for key, values in [
        (f.CONF_TARGET_SOC, [101, "bad"]), (f.CONF_CALENDAR_ENTITY, [3, ["bad"]]),
        (f.CONF_BATTERY_SIZE_KWH, [0, "nan"]), (f.CONF_CHARGE_POWER_KW, [-1, "inf"]),
        (f.CONF_EFFICIENCY, [2, "bad"]), (f.CONF_BUFFER_MINUTES, [-1, "inf"]),
        (f.CONF_FULL_CHARGE_EXTRA_MINUTES, [-1, "inf"]),
    ]:
        for value in values:
            assert key in f._validate_input({**data, key: value})
    assert not f._validate_input({**data, f.CONF_CALENDAR_ENTITY: ["calendar.car"]})


def test_flows():
    asyncio.run(check_flows())


async def check_flows():
    data = valid()
    data[f.FLOW_TARGET_SOC] = data.pop(f.CONF_TARGET_SOC)
    data[f.FLOW_FULL_CHARGE_EXTRA_MINUTES] = data.pop(f.CONF_FULL_CHARGE_EXTRA_MINUTES)
    entry = SimpleNamespace(data=valid(), options={}, unique_id="ev", entry_id="1")
    flow = f.EVAndBatteryChargerConfigFlow()
    flow.hass = Mock()
    flow.hass.config_entries.async_reload = AsyncMock()
    flow._get_reconfigure_entry = lambda: entry
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_mismatch = flow._abort_if_unique_id_configured = Mock()
    flow.async_update_reload_and_abort = lambda *args, **kw: kw
    flow.async_abort = lambda **kw: kw
    options = flow.async_get_options_flow(entry)
    with patch.object(type(options), "config_entry", new_callable=PropertyMock, return_value=entry):
        for obj, step in ((flow, flow.async_step_user), (flow, flow.async_step_reconfigure), (options, options.async_step_init)):
            obj.async_create_entry = obj.async_show_form = lambda **kw: kw
            assert "data_schema" in await step()
            assert (await step({f.CONF_NAME: ""}))["errors"]
            obj.hass = flow.hass
            obj.hass.states.get.return_value = None
            assert (await step(data))["errors"][f.CONF_SOC_SENSOR] == "missing_source"
            obj.hass.states.get.return_value = object()
            result = await step(data)
            assert result.get("data", result.get("data_updates"))[f.CONF_TARGET_SOC] == 0
    with patch.object(f, "hasattr", side_effect=lambda obj, key: False if key == "async_update_reload_and_abort" else hasattr(obj, key), create=True):
        assert (await flow.async_step_reconfigure(data))["reason"] == "reconfigure_successful"


def test_missing_soc_retries():
    import pytest
    from homeassistant.exceptions import ConfigEntryNotReady
    from custom_components.ev_and_battery_charger import async_setup_entry
    hass = Mock()
    hass.states.get.return_value = None
    entry = SimpleNamespace(data=valid(), options={f.CONF_SOC_SENSOR: "sensor.replacement"})
    with pytest.raises(ConfigEntryNotReady):
        asyncio.run(async_setup_entry(hass, entry))
    hass.states.get.assert_called_once_with("sensor.replacement")
