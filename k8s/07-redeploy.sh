#!/bin/bash
# Restart a TinyOlly deployment on the image that is in the local Docker daemon now. Builds nothing.
# The image name comes from the running deployment, so it is whatever k8s is set to use.
#   ./07-redeploy.sh                     the UI (tinyolly-ui)
#   ./07-redeploy.sh tinyolly-sre        another deployment
#   ./07-redeploy.sh --pull [deployment] docker pull the image first (it was pushed from another machine)
set -eu
# Always use the Colima docker daemon (not Docker Desktop / the default colima VM)
unset DOCKER_TLS_VERIFY DOCKER_HOST DOCKER_CERT_PATH
export DOCKER_CONTEXT="${DOCKER_CONTEXT:-colima-${COLIMA_PROFILE:-tinyolly}}"

# Safety: only operate on the local kind cluster (see scripts/lib/kubectx.sh)
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../scripts/lib" && pwd)/kubectx.sh" && require_kind_context || exit 1

PULL=""; DEPLOY=tinyolly-ui
for a in "$@"; do case "$a" in --pull) PULL=1;; -*) echo "usage: $0 [--pull] [deployment]" >&2; exit 2;; *) DEPLOY="$a";; esac; done

IMAGE=$(kubectl get deploy "$DEPLOY" -o jsonpath='{.spec.template.spec.containers[0].image}')
[ -z "$PULL" ] || docker pull "$IMAGE"
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "$IMAGE is not in $DOCKER_CONTEXT: build it, or use --pull" >&2; exit 1; }

echo "Loading $IMAGE into kind..."
kind load docker-image "$IMAGE" --name "${KIND_CLUSTER:-tinyolly}"

echo "Restarting $DEPLOY..."
kubectl rollout restart "deploy/$DEPLOY"
kubectl rollout status "deploy/$DEPLOY" --timeout=180s
echo "Done: $DEPLOY is running $IMAGE"
