#!/usr/bin/env bash
# Build the TS0042 _TZ3000_tzvbimpq end-device firmware with native Zigbee2MQTT compatibility.
# Needs the Telink SDK and toolchain (make -C src/telink -f tools.mk sdk toolchain).
#
# Pins follow the TS0043-MOES board of the same family. The battery is measured on C5:
# the Telink VBAT mode drives its pin high, so it must not share a button pin (upstream BTD2).
set -euo pipefail

sha=${GITHUB_SHA:-$(git rev-parse HEAD)}
config='tzvbimpq;TS0042;SD2u;ID4;SC3u;ID7;BTC5;M;'
mkdir -p artifacts
build_args=(
  DEVICE_TYPE=end_device
  "VERSION_STR=1.1.3-${sha:0:8}"
  "NVM_MIGRATIONS_VERSION=$(cat NVM_MIGRATIONS_VERSION)"
  FILE_VERSION=0x11033003
  TS0042_NATIVE_COMPAT=1
  MANUFACTURER_ID=4417
  IMAGE_TYPE=45637
  "CONFIG_STR=${config}"
  BIN_FILE=../../artifacts/ts0042-native.bin
  OTA_FILE=../../artifacts/ts0042-native.zigbee
)
# Defines such as VERSION_STR are not make dependencies: always build from scratch.
make -C src/telink clean
make -C src/telink -j2 build "${build_args[@]}"
make -C src/telink ota "${build_args[@]}"
# Same payload for the stock Tuya OTA client: stock image type and the highest version.
make -C src/telink ota "${build_args[@]}" OTA_IMAGE_TYPE=54179 OTA_VERSION=0xFFFFFFFF \
  OTA_FILE=../../artifacts/ts0042-native-from-tuya.zigbee

python3 - "$config" <<'PY'
import sys
from binascii import crc32
from pathlib import Path
from struct import unpack_from

payloads = []
for name, image_type, version in (("ts0042-native.zigbee", 45637, 0x11033003),
                                  ("ts0042-native-from-tuya.zigbee", 54179, 0xFFFFFFFF)):
    ota = Path("artifacts", name).read_bytes()
    magic, _, header_size, _, manufacturer, got_type, got_version = unpack_from("<I5HI", ota)
    assert (magic, manufacturer, got_type, got_version) == (0x0BEEF11E, 4417, image_type, version), name
    assert 56 <= header_size < len(ota) and unpack_from("<I", ota, 52)[0] == len(ota), name
    tag, payload_size = unpack_from("<HI", ota, header_size)
    payload = ota[header_size + 6:]
    assert tag == 0 and payload_size == len(payload), name
    assert payload[6:8] == bytes.fromhex("5d02"), name
    assert unpack_from("<I", payload, 0x18)[0] == payload_size, name
    assert unpack_from("<I", payload, payload_size - 4)[0] == crc32(payload[:-4]) ^ 0xFFFFFFFF, name
    assert sys.argv[1].encode() in payload, name
    payloads.append(payload)
assert payloads[0] == payloads[1]
print("OTA images verified")
PY
(cd artifacts && sha256sum ts0042-native.bin ts0042-native.zigbee ts0042-native-from-tuya.zigbee > SHA256SUMS)
