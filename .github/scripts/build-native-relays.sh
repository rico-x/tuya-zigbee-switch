#!/usr/bin/env bash
# Build Tuya relay firmware with native Zigbee2MQTT compatibility (relays on endpoints 1..N,
# stock model ID, Tuya power-on alias, direct On/Off reports to the coordinator).
# Needs the Telink SDK and toolchain (make -C src/telink -f tools.mk sdk toolchain) and Python
# with click.
#
#   ts0003-native: TS0003 _TZ3210_aksyshpw (Tuya/OXT 3-gang, romasku MODULE_TUYA_OXT_A_TS0003).
#     It reports the stock manufacturer name, so Zigbee2MQTT keeps TS0003_switch_module_2
#     (endpoints l1..l3). Inputs are momentary like the stock switch_type. Also built as
#     ts0003-native-from-tuya.zigbee: stock image type 2050 and the highest version.
#   ts0001-native: TS0001 skueekg3 relays already in use (same profile as before).
set -euo pipefail

sha=${GITHUB_SHA:-$(git rev-parse HEAD)}
mkdir -p artifacts

build() {
  local name=$1 compat=$2 image_type=$3 version=$4 config=$5 stock_image_type=${6:-}
  local build_args=(
    DEVICE_TYPE=router
    "VERSION_STR=1.1.3-${sha:0:8}"
    "NVM_MIGRATIONS_VERSION=$(cat NVM_MIGRATIONS_VERSION)"
    "FILE_VERSION=${version}"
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
  if [ -n "$stock_image_type" ]; then
    make -C src/telink ota "${build_args[@]}" "OTA_IMAGE_TYPE=${stock_image_type}" OTA_VERSION=0xFFFFFFFF \
      "OTA_FILE=../../artifacts/${name}-from-tuya.zigbee"
  fi
  python3 - "$name" "$image_type" "$version" "$config" "$stock_image_type" <<'PY'
import sys
from binascii import crc32
from pathlib import Path
from struct import unpack_from

name, image_type, version, config, stock = sys.argv[1], int(sys.argv[2]), int(sys.argv[3], 16), sys.argv[4], sys.argv[5]
model = config.split(";")[1] if not name.startswith("ts0001") else "TS0001"
files = [(f"{name}.zigbee", image_type, version)]
if stock:
    files.append((f"{name}-from-tuya.zigbee", int(stock), 0xFFFFFFFF))
payloads = []
for file, want_type, want_version in files:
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
    assert bytes([6]) + model.encode() in payload, file
    payloads.append(payload)
assert all(p == payloads[0] for p in payloads), name
print(f"{name}: OTA images verified")
PY
}

build ts0003-native TS0003_NATIVE_COMPAT 43642 0x11033001 \
  '_TZ3210_aksyshpw;TS0003;BB1u;LD7;SC2u;RC0;SC3u;RB4;SD2u;RB5;M;' 2050
build ts0001-native TS0001_NATIVE_COMPAT 43535 0x11033001 'skueekg3;WHD02-custom;D5;SB5u;RC3;'
(cd artifacts && sha256sum ./*.bin ./*.zigbee > SHA256SUMS)
