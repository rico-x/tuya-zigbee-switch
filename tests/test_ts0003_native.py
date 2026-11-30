"""TUYA_RELAY_NATIVE_COMPAT built for TS0003 _TZ3210_aksyshpw: relays on endpoints 1-3, inputs on 4-6."""

from typing import Iterator

import pytest

from tests.client import StubProc
from tests.conftest import Device
from tests.zcl_consts import (
    ZCL_ATTR_BASIC_MFR_NAME,
    ZCL_ATTR_BASIC_MODEL_ID,
    ZCL_ATTR_ONOFF,
    ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_MODE,
    ZCL_ATTR_START_UP_ONOFF,
    ZCL_CLUSTER_BASIC,
    ZCL_CLUSTER_ON_OFF,
    ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG,
    ZCL_CMD_ONOFF_OFF,
    ZCL_CMD_ONOFF_ON,
    ZCL_CMD_ONOFF_TOGGLE,
    ZCL_ONOFF_CONFIGURATION_SWITCH_TYPE_MOMENTARY,
    ZCL_START_UP_ONOFF_SET_ONOFF_TO_OFF,
    ZCL_START_UP_ONOFF_SET_ONOFF_TO_ON,
)

NATIVE_BINARY = ["./build/stub/stub_device_ts0003_native"]
CONFIG = "_TZ3210_aksyshpw;TS0003;BB1u;LD7;SC2u;RC0;SC3u;RB4;SD2u;RB5;M;"
RELAY_PINS = {1: "C0", 2: "B4", 3: "B5"}
INPUT_PINS = {1: "C2", 2: "C3", 3: "D2"}  # input N drives relay N, input endpoints are 3 + N
TUYA_POWER_ON = 0x8002
ZCL_REPORT_ATTRIBUTES = 0x0A


@pytest.fixture()
def native() -> Iterator[Device]:
    proc = StubProc(cmd=NATIVE_BINARY, device_config=CONFIG).start()
    yield Device(proc)
    proc.stop()


def coordinator_reports(device: Device, endpoint: int) -> list[bytes]:
    return [
        bytes.fromhex(e.payload["data_hex"])
        for e in device._events
        if e.kind == "zcl_cmd_coordinator"
        and int(e.payload["ep"]) == endpoint
        and int(e.payload["cluster"], 16) == ZCL_CLUSTER_ON_OFF
        and int(e.payload["cmd"], 16) == ZCL_REPORT_ATTRIBUTES
    ]


def test_presents_stock_ts0003_switch_module(native: Device) -> None:
    # Zigbee2MQTT picks TS0003_switch_module_2 (endpoints l1..l3) by this model and manufacturer.
    assert native.read_zigbee_attr(1, ZCL_CLUSTER_BASIC, ZCL_ATTR_BASIC_MODEL_ID) == "TS0003"
    assert native.read_zigbee_attr(1, ZCL_CLUSTER_BASIC, ZCL_ATTR_BASIC_MFR_NAME) == "_TZ3210_aksyshpw"
    for ep in (4, 5, 6):
        assert int(native.read_zigbee_attr(ep, ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG,
                                           ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_MODE)) == ZCL_ONOFF_CONFIGURATION_SWITCH_TYPE_MOMENTARY


@pytest.mark.parametrize("ep", [1, 2, 3])
def test_on_off_drive_own_relay_and_report(native: Device, ep: int) -> None:
    for cmd, state in ((ZCL_CMD_ONOFF_ON, 1), (ZCL_CMD_ONOFF_OFF, 0)):
        native.clear_events()
        native.call_zigbee_cmd(ep, ZCL_CLUSTER_ON_OFF, cmd)
        assert native.get_gpio(RELAY_PINS[ep], refresh=True) == bool(state)
        assert coordinator_reports(native, ep)[-1] == bytes([0x00, 0x00, 0x10, state])
        others = [p for e, p in RELAY_PINS.items() if e != ep]
        assert not any(native.get_gpio(p, refresh=True) for p in others)


@pytest.mark.parametrize("ep", [1, 2, 3])
def test_toggle_switches_off_a_relay_that_is_on(native: Device, ep: int) -> None:
    # The stock firmware turned the relay on with Toggle but never off again.
    native.call_zigbee_cmd(ep, ZCL_CLUSTER_ON_OFF, ZCL_CMD_ONOFF_OFF)
    native.call_zigbee_cmd(ep, ZCL_CLUSTER_ON_OFF, ZCL_CMD_ONOFF_TOGGLE)
    assert native.read_zigbee_attr(ep, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF) == "1"
    native.call_zigbee_cmd(ep, ZCL_CLUSTER_ON_OFF, ZCL_CMD_ONOFF_TOGGLE)
    assert native.read_zigbee_attr(ep, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF) == "0"
    assert native.get_gpio(RELAY_PINS[ep], refresh=True) is False


@pytest.mark.parametrize("relay", [1, 2, 3])
def test_wall_push_button_toggles_its_relay(native: Device, relay: int) -> None:
    before = native.read_zigbee_attr(relay, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF)
    native.click_button(INPUT_PINS[relay])
    after = native.read_zigbee_attr(relay, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF)
    assert after != before
    assert native.get_gpio(RELAY_PINS[relay], refresh=True) == (after == "1")
    for other in RELAY_PINS:
        if other != relay:
            assert native.read_zigbee_attr(other, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_ONOFF) == "0"


@pytest.mark.parametrize("ep", [1, 2, 3])
def test_tuya_power_on_alias_per_channel(native: Device, ep: int) -> None:
    native.write_zigbee_attr(ep, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON, 1)
    assert int(native.read_zigbee_attr(ep, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_START_UP_ONOFF)) == ZCL_START_UP_ONOFF_SET_ONOFF_TO_ON
    native.write_zigbee_attr(ep, ZCL_CLUSTER_ON_OFF, TUYA_POWER_ON, 0)
    assert int(native.read_zigbee_attr(ep, ZCL_CLUSTER_ON_OFF, ZCL_ATTR_START_UP_ONOFF)) == ZCL_START_UP_ONOFF_SET_ONOFF_TO_OFF
