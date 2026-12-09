#!/usr/bin/env bash
# Deploys one backend image to one Railway environment (ADR 0007). Before anything
# reaches Railway, it verifies that CI attested the image on main from the given commit.
# Usage: scripts/deploy-railway.sh <environment> <sha256:digest> <commit-sha>
set -euo pipefail

usage="usage: scripts/deploy-railway.sh <environment> <sha256:digest> <commit-sha>"
environment="${1:?$usage}"
digest="${2:?$usage}"
commit="${3:?$usage}"

# Trust anchors: fixed here, never read from the environment, so a changed variable
# cannot point the gate at another image, repository or workflow.
image="ghcr.io/oscaralfaguz47/accrubook/backend"
repo="oscaralfaguz47/accrubook"
signer_workflow="$repo/.github/workflows/ci.yml"

fail() {
  echo "$*" >&2
  exit 1
}

case "$environment" in
  staging | production) ;;
  *) fail "Unknown environment '$environment'; expected staging or production." ;;
esac
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] ||
  fail "The digest must be sha256:<64 hex characters>; got '$digest'."
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] ||
  fail "The commit must be a full 40-character SHA; got '$commit'."

# Provenance gate: CI's own workflow, on main, from this exact commit, on a GitHub-hosted
# runner. Only fields from the signing certificate are checked, which the workflow cannot
# forge. Any non-zero exit from gh stops the deploy (gh help exit-codes).
echo "Verifying the provenance of $image@$digest"
if ! gh attestation verify "oci://$image@$digest" \
  --repo "$repo" \
  --source-ref refs/heads/main \
  --source-digest "$commit" \
  --signer-workflow "$signer_workflow" \
  --deny-self-hosted-runners >/dev/null; then
  fail "Attestation check failed: $image@$digest was not built by $signer_workflow on main from $commit. Nothing was deployed."
fi
echo "Provenance verified: built by $signer_workflow on refs/heads/main from $commit."
