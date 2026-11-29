#!/usr/bin/env bash
# Sets up the Oracle (OCI) command line from two repo secrets, without printing them:
#   OCI_CONFIG   the "Configuration file preview" text Oracle shows after you add an API key
#   OCI_API_KEY  the API private key (.pem) Oracle let you download at the same time
set -euo pipefail
[ -n "${OCI_CONFIG:-}" ] && [ -n "${OCI_API_KEY:-}" ] || { echo "::error::Add repo secrets OCI_CONFIG and OCI_API_KEY first"; exit 1; }
command -v oci >/dev/null || pip install -q oci-cli >/dev/null
mkdir -p ~/.oci
printf '%s\n' "$OCI_API_KEY" > ~/.oci/key.pem && chmod 600 ~/.oci/key.pem
# Keep the [DEFAULT] values Oracle gave us; point key_file at our copy of the key.
printf '%s\n' "$OCI_CONFIG" | tr -d '\r' | grep -v '^ *key_file' > ~/.oci/config
echo "key_file=$HOME/.oci/key.pem" >> ~/.oci/config
chmod 600 ~/.oci/config
oci setup repair-file-permissions --file ~/.oci/config >/dev/null 2>&1 || true
TENANCY=$(grep -m1 '^ *tenancy' ~/.oci/config | cut -d= -f2 | tr -d ' ')
REGION=$(grep -m1 '^ *region' ~/.oci/config | cut -d= -f2 | tr -d ' ')
[ -n "$TENANCY" ] || { echo "::error::OCI_CONFIG has no tenancy= line; paste the whole preview"; exit 1; }
echo "TENANCY=$TENANCY" >> "$GITHUB_ENV"
echo "OCI_CLI_REGION=$REGION" >> "$GITHUB_ENV"
echo "Oracle login ready (region $REGION)"
