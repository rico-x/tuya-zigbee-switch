"""TS0001_NATIVE_COMPAT: relay on endpoint 1, stock TS0001 identity, Tuya power-on alias."""

from typing import Iterator

import pytest

from tests.client import StubProc
from tests.conftest import Device
from tests.zcl_consts import (
    ZCL_ATTR_BASIC_MODEL_ID,
    ZCL_ATTR_ONOFF,
    ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_MODE,
    ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_RELAY_MODE,
    ZCL_ATTR_START_UP_ONOFF,
    ZCL_CLUSTER_BASIC,
    ZCL_CLUSTER_ON_OFF,
    ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG,
    ZCL_CMD_ONOFF_OFF,
    ZCL_CMD_ONOFF_ON,
    ZCL_ONOFF_CONFIGURATION_RELAY_MODE_RISE,
    ZCL_ONOFF_CONFIGURATION_SWITCH_TYPE_MOMENTARY,
    ZCL_START_UP_ONOFF_SET_ONOFF_TO_OFF,
    ZCL_START_UP_ONOFF_SET_ONOFF_TO_ON,
    ZCL_START_UP_ONOFF_SET_ONOFF_TO_PREVIOUS,
    ZCL_START_UP_ONOFF_SET_ONOFF_TOGGLE,
)

NATIVE_BINARY = ["./build/stub/stub_device_ts0001_native"]
STANDARD_BINARY = ["./build/stub/stub_device"]
CONFIG = "skueekg3;WHD02-custom;D5;SB5u;RC3;"
RELAY_PIN = "C3"
SWITCH_PIN = "B5"
TUYA_POWER_ON = 0x8002
ZCL_REPORT_ATTRIBUTES = 0x0A


@pytest.fixture()
def native() -> Iterator[Device]:
    proc = StubProc(cmd=NATIVE_BINARY, device_config=CONFIG).start()
    yield Device(proc)
    proc.stop()


def coordinator_reports(device: Device) -> list[bytes]:
    return [
        bytes.fromhex(e.payload["data_hex"])
        for e in device._events
        if e.kind == "zcl_cmd_coordinator"
        and int(e.payload["ep"]) == 1
        and int(e.payload["cluster"], 16) == ZCL_CLUSTER_ON_OFF
        and int(e.payload["cmd"], 16) == ZCL_REPORT_ATTRIBUTES
    ]


def test_presents_stock_ts0001_with_relay_on_endpoint_1(native: Device) -> None:
    assert native.read_zigbee_attr(1, ZCL_CLUSTER_BASIC, ZCL_ATTR_BASIC_MODEL_ID) == "TS0001"
    assert native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF) in ("0", "1")
    # the wired input moves to endpoint 2
    native.read_zigbee_attr(2, ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG, ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_MODE)
    assert not native.p.exec(
        f"zcl_read 1 0x{ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG:04X} 0x{ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_MODE:04X}"
    ).ok


@pytest.mark.parametrize("cmd,state", [(ZCL_CMD_ONOFF_ON, 1), (ZCL_CMD_ONOFF_OFF, 0)])
def test_endpoint_1_drives_relay_and_reports_to_coordinator(native: Device, cmd: int, state: int) -> None:
    native.call_zigbee_cmd(1, ZCL_CLUSTER_ON_OFF, ZCL_CMD_ONOFF_OFF if state else ZCL_CMD_ONOFF_ON)
    native.clear_events()
    native.call_zigbee_cmd(1, ZCL_CLUSTER_ON_OFF, cmd)
    assert native.get_gpio(RELAY_PIN, refresh=True) == bool(state)
    assert coordinator_reports(native)[-1] == bytes([0x00, 0x00, 0x10, state])


def test_wired_input_toggles_relay_and_reports(native: Device) -> None:
    # default toggle mode: every change of the wired input position flips the relay
    before = native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF)
    native.clear_events()
    native.press_button(SWITCH_PIN)
    after = native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF)
    assert after != before
    assert native.get_gpio(RELAY_PIN, refresh=True) == (after == "1")
    assert coordinator_reports(native)[-1][3] == int(after)
    native.release_button(SWITCH_PIN)
    assert native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF) == before
    assert coordinator_reports(native)[-1][3] == int(before)


@pytest.mark.parametrize(
    "tuya,startup",
    [
        (0, ZCL_START_UP_ONOFF_SET_ONOFF_TO_OFF),
        (1, ZCL_START_UP_ONOFF_SET_ONOFF_TO_ON),
        (2, ZCL_START_UP_ONOFF_SET_ONOFF_TO_PREVIOUS),
    ],
)
def test_tuya_power_on_alias_follows_both_attributes(native: Device, tuya: int, startup: int) -> None:
    native.write_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON, tuya)
    assert int(native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_START_UP_ONOFF)) == startup
    native.write_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_START_UP_ONOFF, ZCL_START_UP_ONOFF_SET_ONOFF_TOGGLE)
    assert int(native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON)) == 0xFF
    native.write_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_START_UP_ONOFF, startup)
    assert int(native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON)) == tuya


def test_invalid_tuya_power_on_value_keeps_mode(native: Device) -> None:
    native.write_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON, 0)
    native.write_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON, 7)
    assert int(native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_START_UP_ONOFF)) == ZCL_START_UP_ONOFF_SET_ONOFF_TO_OFF
    assert int(native.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON)) == 0


def test_settings_survive_switch_from_standard_build() -> None:
    """NV is indexed by switch/relay number, so OTA to the native layout keeps settings."""
    with StubProc(cmd=STANDARD_BINARY, device_config=CONFIG) as proc:
        std = Device(proc)
        std.write_zigbee_attr(1, ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG, ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_MODE,
                              ZCL_ONOFF_CONFIGURATION_SWITCH_TYPE_MOMENTARY)
        std.write_zigbee_attr(1, ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG, ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_RELAY_MODE,
                              ZCL_ONOFF_CONFIGURATION_RELAY_MODE_RISE)
        std.write_zigbee_attr(2, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_START_UP_ONOFF, ZCL_START_UP_ONOFF_SET_ONOFF_TO_OFF)

    with StubProc(cmd=NATIVE_BINARY, device_config=CONFIG) as proc:
        nat = Device(proc)
        assert int(nat.read_zigbee_attr(2, ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG,
                                        ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_MODE)) == ZCL_ONOFF_CONFIGURATION_SWITCH_TYPE_MOMENTARY
        assert int(nat.read_zigbee_attr(2, ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG,
                                        ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_RELAY_MODE)) == ZCL_ONOFF_CONFIGURATION_RELAY_MODE_RISE
        assert int(nat.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_START_UP_ONOFF)) == ZCL_START_UP_ONOFF_SET_ONOFF_TO_OFF
        assert int(nat.read_zigbee_attr(1, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON)) == 0
