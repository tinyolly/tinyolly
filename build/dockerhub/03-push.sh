#!/bin/bash
# Build <target> for linux/amd64 and linux/arm64 and push it to Docker Hub (run ./01-login.sh once first).
#   ./03-push.sh <core|ui|sre|agents|all> [version]
# Pushing "ui" alone needs python-base:<version> already on Docker Hub (push "core" first for a new version).
# Cross-building needs QEMU in the Colima VM; PLATFORMS=linux/arm64 limits it to one platform.
set -euo pipefail
PUSH=1 exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/02-build.sh" "$@"
