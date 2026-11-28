#!/bin/bash
set -e

# Push the agents add-on images to Docker Hub. Run ./02-build-agents.sh first.
# Usage: ./03-push-agents.sh [version]

# Always use the Colima docker daemon
unset DOCKER_TLS_VERIFY DOCKER_HOST DOCKER_CERT_PATH
export DOCKER_CONTEXT="${DOCKER_CONTEXT:-colima-${COLIMA_PROFILE:-tinyolly}}"

VERSION=${1:-"latest"}
DOCKER_HUB_ORG=${DOCKER_HUB_ORG:-"tinyolly"}

for IMAGE in agents-shopbot agents-website-fetcher; do
  echo "Pushing $DOCKER_HUB_ORG/$IMAGE:$VERSION..."
  docker push "$DOCKER_HUB_ORG/$IMAGE:$VERSION"
  if [ "$VERSION" != "latest" ]; then docker push "$DOCKER_HUB_ORG/$IMAGE:latest"; fi
  echo "✓ Pushed $DOCKER_HUB_ORG/$IMAGE:$VERSION"
done
