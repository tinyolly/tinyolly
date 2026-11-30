#!/usr/bin/env bash
# Shared preflight: source this from setup scripts. Fails fast with a fix hint.
# Usage: source "$(dirname "$0")/../scripts/lib/preflight.sh"   (then call tinyolly_preflight)
source "$(dirname "${BASH_SOURCE[0]}")/docker-context.sh"
tinyolly_preflight() {
  local profile="${COLIMA_PROFILE:-tinyolly}"
  command -v docker >/dev/null || { echo "ERROR: docker CLI missing (brew install docker)" >&2; return 1; }
  tinyolly_docker_context
  if ! docker info >/dev/null 2>&1; then
    echo "ERROR: docker daemon unreachable. Run: ./scripts/colima-up.sh" >&2; return 1
  fi
  local mem_bytes; mem_bytes=$(docker info --format '{{.MemTotal}}')
  if (( mem_bytes < 3500000000 )); then
    echo "WARN: docker VM has <3.5GB RAM; builds may be OOM-killed (COLIMA_MEMORY=...)." >&2
  fi
  echo "preflight OK (context: $(docker context show), arch: $(uname -m), vm mem: $((mem_bytes/1024/1024)) MiB)"
}
