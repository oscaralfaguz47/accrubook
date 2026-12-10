#!/usr/bin/env bash
# Installs the Railway CLI from its GitHub release, pinned by version and SHA-256
# (ADR 0007). Never from npm: that package's install script downloads the binary
# without checking it. Fails closed: every check runs before the binary is installed.
# Usage: scripts/install-railway-cli.sh <install-dir>   (or `make railway-cli`)
set -euo pipefail

install_dir="${1:?usage: scripts/install-railway-cli.sh <install-dir>}"

# Upgrade all three together, from `gh release view v<version> -R railwayapp/cli --json assets`,
# once the release is at least 7 days old (the same cooldown Dependabot uses, ADR 0006).
version="5.75.0"
asset="railway-v${version}-x86_64-unknown-linux-musl.tar.gz"
sha256="ba5d9fb5dce1c59789f4216e6b754becd75025ed740388452be55aae83720400"

platform="$(uname -s)-$(uname -m)"
if [ "$platform" != "Linux-x86_64" ]; then
  echo "Only the Linux x86_64 build is pinned; this machine is $platform." >&2
  exit 1
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# HTTPS only, including GitHub's redirect to its download host.
curl --fail --silent --show-error --location --retry 3 \
  --proto '=https' --proto-redir '=https' \
  --output "$work/$asset" \
  "https://github.com/railwayapp/cli/releases/download/v${version}/${asset}"

# Check the archive before anything reads it.
if ! printf '%s  %s\n' "$sha256" "$work/$asset" | sha256sum --check --strict --status; then
  echo "SHA-256 of $asset does not match the pinned digest. Nothing was installed." >&2
  exit 1
fi

tar -xzf "$work/$asset" -C "$work" railway

# The binary must report the pinned version. RAILWAY_NO_AUTO_UPDATE keeps this check
# from starting a self-update (ADR 0007, fact 26).
reported="$(RAILWAY_NO_AUTO_UPDATE=1 "$work/railway" --version)"
if [ "$reported" != "railway $version" ]; then
  echo "The binary reports '$reported', expected 'railway $version'. Nothing was installed." >&2
  exit 1
fi

mkdir -p "$install_dir"
install -m 0755 "$work/railway" "$install_dir/railway"
echo "Installed railway $version to $install_dir (SHA-256 verified)."
