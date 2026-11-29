#!/usr/bin/env bash
# Build TS0041 _TZ3000_0cxtpylt and TS0042 _TZ3000_tzvbimpq end-device firmware with native
# Zigbee2MQTT compatibility. Needs the Telink SDK and toolchain
# (make -C src/telink -f tools.mk sdk toolchain) and Python with click.
#
# Each model gets <name>.bin, <name>.zigbee (romasku OTA) and <name>-from-tuya.zigbee: the same
# payload under the stock Tuya image type and the highest version, for the stock OTA client.
#
# TS0042 pins follow the TS0043-MOES board of the same family. Its battery is measured on C5:
# the Telink VBAT mode drives its pin high, so it must not share a button pin (upstream BTD2).
set -euo pipefail

sha=${GITHUB_SHA:-$(git rev-parse HEAD)}
mkdir -p artifacts

build() {
  local name=$1 compat=$2 image_type=$3 config=$4
  local build_args=(
    DEVICE_TYPE=end_device
    "VERSION_STR=1.1.3-${sha:0:8}"
    "NVM_MIGRATIONS_VERSION=$(cat NVM_MIGRATIONS_VERSION)"
    FILE_VERSION=0x11033003
    "${compat}=1"
    MANUFACTURER_ID=4417
    "IMAGE_TYPE=${image_type}"
    "CONFIG_STR=${config}"
    "BIN_FILE=../../artifacts/${name}.bin"
    "OTA_FILE=../../artifacts/${name}.zigbee"
  )
  # Defines such as VERSION_STR are not make dependencies: always build from scratch.
  make -C src/telink clean
  make -C src/telink -j2 build "${build_args[@]}"
  make -C src/telink ota "${build_args[@]}"
  make -C src/telink ota "${build_args[@]}" OTA_IMAGE_TYPE=54179 OTA_VERSION=0xFFFFFFFF \
    "OTA_FILE=../../artifacts/${name}-from-tuya.zigbee"
  python3 - "$name" "$image_type" "$config" <<'PY'
import sys
from binascii import crc32
from pathlib import Path
from struct import unpack_from

name, image_type, config = sys.argv[1], int(sys.argv[2]), sys.argv[3]
payloads = []
for file, want_type, want_version in ((f"{name}.zigbee", image_type, 0x11033003),
                                      (f"{name}-from-tuya.zigbee", 54179, 0xFFFFFFFF)):
    ota = Path("artifacts", file).read_bytes()
    magic, _, header_size, _, manufacturer, got_type, got_version = unpack_from("<I5HI", ota)
    assert (magic, manufacturer, got_type, got_version) == (0x0BEEF11E, 4417, want_type, want_version), file
    assert 56 <= header_size < len(ota) and unpack_from("<I", ota, 52)[0] == len(ota), file
    tag, payload_size = unpack_from("<HI", ota, header_size)
    payload = ota[header_size + 6:]
    assert tag == 0 and payload_size == len(payload), file
    assert payload[6:8] == bytes.fromhex("5d02"), file
    assert unpack_from("<I", payload, 0x18)[0] == payload_size, file
    assert unpack_from("<I", payload, payload_size - 4)[0] == crc32(payload[:-4]) ^ 0xFFFFFFFF, file
    assert config.encode() in payload, file
    payloads.append(payload)
assert payloads[0] == payloads[1], name
print(f"{name}: OTA images verified")
PY
}

build ts0041-native TS0041_NATIVE_COMPAT 45636 'itb0omhv;TS0041;D5;SB5u;BTC5;IC0;BD4dD7;M;'
build ts0042-native TS0042_NATIVE_COMPAT 45637 'tzvbimpq;TS0042;SD2u;ID4;SC3u;ID7;BTC5;M;'
(cd artifacts && sha256sum ./*.bin ./*.zigbee > SHA256SUMS)
