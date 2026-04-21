#!/usr/bin/env bash
set -euo pipefail

# default mode to "none" if not supplied
MODE=${1:-none}
shift || true

# parse optional -n flag for foreground
DETACH="-d"
if [[ "${1:-}" == "-n" ]]; then
  DETACH=""
  shift
fi

# pick the compose files
case "$MODE" in
  none)    FILES="-f docker-compose.yml" ;;
  ingress) FILES="-f docker-compose.yml -f docker-compose.ingress.yml" ;;
  egress)  FILES="-f docker-compose.yml -f docker-compose.egress.yml" ;;
  *)       echo "Unknown mode: $MODE" >&2; exit 1 ;;
esac

echo "→ Tearing down any previous containers (mode=$MODE)…"
docker compose $FILES down --remove-orphans

echo "→ Starting mode: $MODE"
docker compose $FILES up --build $DETACH --remove-orphans
