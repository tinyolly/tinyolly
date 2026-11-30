#!/usr/bin/env bash
# Copy the built-in dashboards from dashboards/ (the source of truth) into the UI's Docker build context.
set -euo pipefail
cd "$(dirname "$0")/.."
dest=docker/apps/tinyolly-ui/dashboards
mkdir -p "$dest"
rm -f "$dest"/*.json
cp dashboards/*.json "$dest"/
echo "synced $(ls "$dest"/*.json | wc -l | tr -d ' ') dashboards"
