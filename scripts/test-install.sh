#!/bin/sh
# Run the installer in every mode against a throwaway deployment. Run scripts/test.sh first: it downloads the battery.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/batteries/xmemory"
cp .battery/xmemory.toml "$work/batteries/xmemory/appa.toml"
cat >"$work/appa.toml" <<'TOML'
include = ["batteries/xmemory/appa.toml"]

[policy]
version = 2

[[policy.authority]]
name = "hitl"
permits = { trust_below = "trusted", audience_missing = ["public"], attention = ["*"] }

[externals]
timeout_ms = 5000
max_body_bytes = 65536

[externals.authorities.hitl]
builtin = "hitl"
TOML
cp "$work/appa.toml" "$work/original.toml"
for mode in write-always-ask write-content-check write-session-review uninstall; do
  ./install.sh "$mode" --config "$work/appa.toml"
done
cmp "$work/original.toml" "$work/appa.toml"
echo "install.sh: every mode installed, and uninstall restored the config"
