#!/bin/bash
# Build TinyOlly images.
#   ./02-build.sh <target> [version]      native arch, loaded into the local docker (for testing; nothing is pushed)
#   ./03-push.sh  <target> [version]      multi-arch build pushed to Docker Hub (calls this script with PUSH=1)
#
# Targets: core (python-base, otlp-receiver, ui, mcp, opamp-server, otel-supervisor), ui, sre,
#          agents (shopbot + website-fetcher; needs the agentgateway-demo repo, or AGW_DEMO_DIR), all (core + sre).
# Version defaults to "latest"; any other version is tagged as both <version> and latest.
# Env: DOCKER_HUB_ORG (default tinyolly), PLATFORMS for pushes (default linux/amd64,linux/arm64),
#      NO_CACHE=1 for an uncached build.
set -euo pipefail
TARGET="${1:-}"; VERSION="${2:-latest}"
ORG="${DOCKER_HUB_ORG:-tinyolly}"
PUSH="${PUSH:-}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
case "$TARGET" in core|ui|sre|agents|all) ;; *) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 2;; esac

# Pin the Colima docker daemon locally; CI (GitHub Actions sets CI=true) uses its own buildx builder.
if [ -z "${CI:-}" ]; then
  unset DOCKER_TLS_VERIFY DOCKER_HOST DOCKER_CERT_PATH
  export DOCKER_CONTEXT="${DOCKER_CONTEXT:-colima-${COLIMA_PROFILE:-tinyolly}}"
fi

if [ -n "$PUSH" ]; then
  PLATFORM="${PLATFORMS:-linux/amd64,linux/arm64}"
  OUTPUT=--push
  # Multi-platform builds need a docker-container builder. CI's setup-buildx-action already made one.
  if [ -z "${CI:-}" ]; then
    docker buildx inspect tinyolly-multiarch >/dev/null 2>&1 \
      || docker buildx create --name tinyolly-multiarch --driver docker-container "$DOCKER_CONTEXT" >/dev/null
    docker buildx use tinyolly-multiarch
  fi
else
  case "$(uname -m)" in
    x86_64) PLATFORM=linux/amd64 ;;
    arm64|aarch64) PLATFORM=linux/arm64 ;;
    *) echo "Unsupported architecture: $(uname -m)" >&2; exit 1 ;;
  esac
  OUTPUT=--load
  [ -n "${CI:-}" ] || docker buildx use "$DOCKER_CONTEXT"   # the context's built-in builder can see local images
fi

# build <image> <dockerfile> <context> [extra buildx args...]
build() {
  local name=$1 dockerfile=$2 context=$3; shift 3
  local tags=(-t "$ORG/$name:$VERSION")
  [ "$VERSION" = latest ] || tags+=(-t "$ORG/$name:latest")
  echo "── $ORG/$name:$VERSION ($PLATFORM${PUSH:+, push})"
  docker buildx build --platform "$PLATFORM" ${NO_CACHE:+--no-cache} -f "$dockerfile" "${tags[@]}" "$@" "$OUTPUT" "$context"
}
# ui and otlp-receiver build FROM python-base. Pushes use the just-pushed tag from the registry.
BASE=(--build-arg "BASE_IMAGE=$ORG/python-base:$VERSION")

D="$ROOT/docker"; F="$D/dockerfiles"
build_ui() { build ui "$F/Dockerfile.tinyolly-ui" "$D" --build-arg APP_DIR=tinyolly-ui "${BASE[@]}"; }
build_core() {
  build python-base "$F/Dockerfile.tinyolly-python-base" "$D"
  build otlp-receiver "$F/Dockerfile.tinyolly-otlp-receiver" "$D" --build-arg APP_DIR=tinyolly-otlp-receiver "${BASE[@]}"
  build_ui
  build mcp "$F/Dockerfile.tinyolly-mcp" "$ROOT"          # context is the repo root: it bundles docs/*.md
  build opamp-server "$F/Dockerfile.tinyolly-opamp-server" "$D"
  build otel-supervisor "$F/Dockerfile.otel-supervisor" "$D"
}
build_sre() { build sre "$D/apps/tinyolly-sre/Dockerfile" "$D/apps/tinyolly-sre"; }
build_agents() {
  local agw="${AGW_DEMO_DIR:-$ROOT/../agentgateway-demo}"
  [ -d "$agw/shopping-agent" ] && [ -d "$agw/tinyolly/questions" ] || { echo "agentgateway-demo not found at $agw (set AGW_DEMO_DIR)" >&2; exit 1; }
  # The shopping bot is the base agent plus the Astronomy Shop questions (as in agentgateway-demo/tinyolly/deploy.sh).
  local ctx; ctx=$(mktemp -d); trap 'rm -rf "$ctx"' EXIT
  cp -R "$agw/shopping-agent/." "$ctx/"; rm -rf "$ctx/questions" "$ctx/__pycache__"; cp -R "$agw/tinyolly/questions" "$ctx/questions"
  build agents-shopbot "$ctx/Dockerfile" "$ctx"
  build agents-website-fetcher "$agw/registry/website-fetcher/Dockerfile" "$agw/registry/website-fetcher"
}

case "$TARGET" in
  core) build_core ;;
  ui) build_ui ;;
  sre) build_sre ;;
  agents) build_agents ;;
  all) build_core; build_sre ;;
esac

# A broken python-base once shipped without the storage libraries: check the UI image can import them.
if [ "$TARGET" = core ] || [ "$TARGET" = ui ] || [ "$TARGET" = all ]; then
  docker run --rm "$ORG/ui:$VERSION" python3 -c "import aiosqlite, zstandard, msgpack" \
    || { echo "✗ $ORG/ui:$VERSION is missing aiosqlite/zstandard/msgpack" >&2; exit 1; }
  echo "✓ $ORG/ui:$VERSION imports its storage libraries"
fi
if [ -n "$PUSH" ]; then echo "✓ $TARGET pushed ($VERSION, $PLATFORM)"; else echo "✓ $TARGET built ($VERSION); publish with ./03-push.sh $TARGET $VERSION"; fi
