#!/bin/bash
set -euo pipefail
# Compose bind secrets preserve host UID on Docker Desktop. The official
# _FILE checker requires the service UID even when its entrypoint starts root.
# Read privately as root, keep auth only in memory, then use official UID drop.
export NEO4J_AUTH="$(cat /run/secrets/neo4j_auth)"
unset NEO4J_AUTH_FILE
exec /startup/docker-entrypoint.sh "$@"
