#!/bin/sh
# Replay the tests against the xmemory battery of one OpenAPPA release.
set -eu
cd "$(dirname "$0")/.."
version=${APPA_BATTERY_VERSION:-v0.48.0}
mkdir -p .battery
curl -fsSL "https://raw.githubusercontent.com/archestra-ai/OpenAPPA/$version/marketplace/batteries/xmemory/appa.toml" -o .battery/xmemory.toml
appa replay --config write-always-ask/appa.toml write-always-ask/tests/
appa replay --config write-content-check/appa.toml write-content-check/tests/ tests/other-tools.appa
appa replay --config write-session-review/appa.toml write-session-review/tests/ tests/other-tools.appa
