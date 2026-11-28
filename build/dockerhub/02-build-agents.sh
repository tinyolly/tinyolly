#!/bin/bash
set -e

# Build the agents add-on images locally (native arch): the shopping bot and the website-fetcher MCP server.
# Their source is the agentgateway-demo repo next to this one (or set AGW_DEMO_DIR).
# Usage: ./02-build-agents.sh [version]
# To push, run: ./03-push-agents.sh [version]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGW="${AGW_DEMO_DIR:-$SCRIPT_DIR/../../../agentgateway-demo}"
[ -d "$AGW/shopping-agent" ] && [ -d "$AGW/tinyolly/questions" ] || { echo "agentgateway-demo not found at $AGW (set AGW_DEMO_DIR)" >&2; exit 1; }

# Always use the Colima docker daemon
unset DOCKER_TLS_VERIFY DOCKER_HOST DOCKER_CERT_PATH
export DOCKER_CONTEXT="${DOCKER_CONTEXT:-colima-${COLIMA_PROFILE:-tinyolly}}"

VERSION=${1:-"latest"}
DOCKER_HUB_ORG=${DOCKER_HUB_ORG:-"tinyolly"}
case "$(uname -m)" in
  x86_64)        PLATFORM="linux/amd64" ;;
  arm64|aarch64) PLATFORM="linux/arm64" ;;
  *) echo "Unsupported architecture: $(uname -m)"; exit 1 ;;
esac
docker buildx use "$DOCKER_CONTEXT"

# The shopping bot is the base agent plus the Astronomy Shop questions (as in agentgateway-demo/tinyolly/deploy.sh).
CTX=$(mktemp -d); trap 'rm -rf "$CTX"' EXIT
cp -R "$AGW/shopping-agent/." "$CTX/"; rm -rf "$CTX/questions" "$CTX/__pycache__"; cp -R "$AGW/tinyolly/questions" "$CTX/questions"

build() {  # name, context
  echo "Building $DOCKER_HUB_ORG/$1:$VERSION ($PLATFORM)..."
  docker buildx build --platform "$PLATFORM" --no-cache -t "$DOCKER_HUB_ORG/$1:latest" -t "$DOCKER_HUB_ORG/$1:$VERSION" --load "$2"
  echo "✓ Built $DOCKER_HUB_ORG/$1:$VERSION"
}
build agents-shopbot "$CTX"
build agents-website-fetcher "$AGW/registry/website-fetcher"

echo ""
echo "Next step - push to Docker Hub:  ./03-push-agents.sh $VERSION"
