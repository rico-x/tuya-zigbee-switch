"""TUYA_NATIVE_COMPAT built for TS0042: stock identity and one Tuya action per button endpoint."""

from typing import Iterator

import pytest
from client import StubProc
from conftest import Device, wait_for
from zcl_consts import (
    ZCL_ATTR_BASIC_MODEL_ID,
    ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_ACTIONS,
    ZCL_CLUSTER_BASIC,
    ZCL_CLUSTER_ON_OFF,
    ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG,
)

NATIVE_BINARY = ["./build/stub/stub_end_device_ts0042_native"]
CONFIG = "tzvbimpq;TS0042;SD2u;ID4;SC3u;ID7;BTC5;M;"
BUTTON_PINS = {1: "D2", 2: "C3"}
TUYA_ACTION = 0xFD
TOGGLE_READ_STATE = 0x05
ATTR_BINDED_MODE = 0xFF05  # romasku switch_binded_mode
BINDED_MODE_RISE = 1


@pytest.fixture()
def native() -> Iterator[Device]:
    proc = StubProc(cmd=NATIVE_BINARY, device_config=CONFIG).start()
    yield Device(proc)
    proc.stop()


def tuya_actions(device: Device) -> list[tuple[int, bytes]]:
    return [
        (int(e.payload["ep"]), bytes.fromhex(e.payload["data_hex"]))
        for e in device._events
        if e.kind == "zcl_cmd_coordinator"
        and int(e.payload["cluster"], 16) == ZCL_CLUSTER_ON_OFF
        and int(e.payload["cmd"], 16) == TUYA_ACTION
    ]


def test_presents_stock_ts0042(native: Device) -> None:
    assert native.read_zigbee_attr(1, ZCL_CLUSTER_BASIC, ZCL_ATTR_BASIC_MODEL_ID) == "TS0042"


def test_model_id_ignores_legacy_profile() -> None:
    with StubProc(cmd=NATIVE_BINARY, device_config=CONFIG.replace(";TS0042;", ";TS0042-MOES;")) as proc:
        assert Device(proc).read_zigbee_attr(1, ZCL_CLUSTER_BASIC, ZCL_ATTR_BASIC_MODEL_ID) == "TS0042"


@pytest.mark.parametrize("endpoint", [1, 2])
def test_each_button_sends_single_from_its_endpoint(native: Device, endpoint: int) -> None:
    native.clear_events()
    native.press_button(BUTTON_PINS[endpoint])
    wait_for(lambda: tuya_actions(native))
    assert tuya_actions(native) == [(endpoint, b"\x00")]
    native.release_button(BUTTON_PINS[endpoint])
    native.step_time(1000)
    assert tuya_actions(native) == [(endpoint, b"\x00")]


@pytest.mark.parametrize("endpoint", [1, 2])
def test_direct_binding_defaults(native: Device, endpoint: int) -> None:
    action = native.read_zigbee_attr(endpoint, ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG,
                                     ZCL_ATTR_ONOFF_CONFIGURATION_SWITCH_ACTIONS)
    binded = native.read_zigbee_attr(endpoint, ZCL_CLUSTER_ON_OFF_SWITCH_CONFIG, ATTR_BINDED_MODE)
    assert (int(action), int(binded)) == (TOGGLE_READ_STATE, BINDED_MODE_RISE)
