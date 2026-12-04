#!/usr/bin/env bash
# Smoke test of the production backend image (ADR 0007: build once, promote the same image).
#
# Runs the image the way Railway does (pre-deploy migrations, then gunicorn with
# production settings, HTTPS behind a proxy) against a throwaway PostgreSQL, and fails
# unless the pre-deploy behaves and /api/health/ reports "ok".
# Usage: scripts/smoke-image.sh <image> <revision>   (or `make smoke-image`)
set -euo pipefail

image="${1:?usage: scripts/smoke-image.sh <image> <revision>}"
revision="${2:?usage: scripts/smoke-image.sh <image> <revision>}"
name="accrubook-smoke"
port="8001" # 8000 is the development backend from docker-compose.yml

# The image must say which commit it was built from (OCI label), so an image in the
# registry can always be traced back to its source. Checked before any container starts.
label="$(docker image inspect \
  --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' "$image")"
if [ "$label" != "$revision" ]; then
  echo "Revision label is '$label', expected '$revision'." >&2
  exit 1
fi

# psycopg's bundled OpenSSL trusts only the CA bundle that SSL_CERT_FILE names. Without
# it, verify-full connections to Neon fail (ADR 0007).
if ! docker run --rm "$image" sh -c 'test -s "$SSL_CERT_FILE"'; then
  echo "SSL_CERT_FILE is unset or does not name a non-empty file in the image." >&2
  exit 1
fi

cleanup() {
  local status=$?
  if [ "$status" -ne 0 ]; then
    echo "Smoke test failed. Logs of the API container:"
    docker logs "$name-api" 2>&1 || true
  fi
  docker rm --force "$name-api" "$name-db" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

docker network create "$name" >/dev/null

# Same image tag as the db service in docker-compose.yml.
docker run --detach --name "$name-db" --network "$name" \
  --env POSTGRES_PASSWORD=smoke-test-only \
  postgres:17-alpine >/dev/null
db_url="postgres://postgres:smoke-test-only@$name-db:5432/postgres"

# The postgres image restarts once after initdb; wait until it accepts TCP connections.
# A failing condition never trips `set -e`, so running out of attempts must fail explicitly.
db_ready=false
for attempt in $(seq 1 15); do
  if docker exec "$name-db" pg_isready --host localhost --username postgres >/dev/null; then
    db_ready=true
    break
  fi
  echo "Attempt $attempt/15: PostgreSQL not ready yet, retrying in 2 seconds."
  sleep 2
done
if [ "$db_ready" != true ]; then
  echo "PostgreSQL did not accept connections after 15 attempts (30 seconds)." >&2
  exit 1
fi

# Pre-deploy (ADR 0007). Without DATABASE_DIRECT_URL it must refuse to run instead of
# migrating through DATABASE_URL, which is the pooled endpoint on Railway.
if output="$(docker run --rm --network "$name" \
  --env DJANGO_SECRET_KEY=smoke-test-only-not-a-real-secret \
  --env DATABASE_URL="$db_url" \
  "$image" /app/bin/predeploy 2>&1)"; then
  echo "Pre-deploy ran without DATABASE_DIRECT_URL:" >&2
  echo "$output" >&2
  exit 1
fi
if [[ "$output" != *"DATABASE_DIRECT_URL is required"* ]]; then
  echo "Pre-deploy failed for an unexpected reason:" >&2
  echo "$output" >&2
  exit 1
fi

# With it, migrations run over the direct URL. DATABASE_URL points to a host that cannot
# exist (.invalid), so a script that used it would fail here.
docker run --rm --network "$name" \
  --env DJANGO_SECRET_KEY=smoke-test-only-not-a-real-secret \
  --env DATABASE_URL=postgres://unused@pooled-url-must-not-be-used.invalid/none \
  --env DATABASE_DIRECT_URL="$db_url" \
  "$image" /app/bin/predeploy

# A second run applies nothing: the deploy can be retried safely.
output="$(docker run --rm --network "$name" \
  --env DJANGO_SECRET_KEY=smoke-test-only-not-a-real-secret \
  --env DATABASE_URL=postgres://unused@pooled-url-must-not-be-used.invalid/none \
  --env DATABASE_DIRECT_URL="$db_url" \
  "$image" /app/bin/predeploy)"
if [[ "$output" != *"No migrations to apply."* ]]; then
  echo "Second pre-deploy run was not a no-op:" >&2
  echo "$output" >&2
  exit 1
fi
echo "Pre-deploy checks passed."

# Only the required variables are set, so every other setting keeps its production
# default (HTTPS only, JSON logs, API docs off). These values are throwaway.
docker run --detach --name "$name-api" --network "$name" \
  --publish "127.0.0.1:$port:8000" \
  --env DJANGO_SECRET_KEY=smoke-test-only-not-a-real-secret \
  --env DATABASE_URL="$db_url" \
  --env GUNICORN_WORKERS=2 \
  "$image" >/dev/null

# Railway terminates TLS and sends X-Forwarded-Proto: https; without it the app
# redirects to HTTPS. Until gunicorn listens and PostgreSQL accepts connections,
# Docker's port forwarder resets the connection or the API answers 503, so each
# attempt is a fresh request and the API gets up to 30 seconds to become ready.
response=""
for attempt in $(seq 1 15); do
  if response="$(curl --fail --silent --show-error --max-time 5 \
    --header "X-Forwarded-Proto: https" \
    "http://localhost:$port/api/health/")"; then
    break
  fi
  echo "Attempt $attempt/15: API not ready yet, retrying in 2 seconds."
  sleep 2
done
echo "$response"

# A redirect (301) is not an error for curl, so the body is checked as well.
if [[ "$response" != *'"status": "ok"'* ]]; then
  echo "Unexpected health response." >&2
  exit 1
fi
echo "Smoke test passed: $image"
