#!/usr/bin/env bash
# Repair a stale Colima docker context. Source this, then call tinyolly_docker_context.
# Colima writes the context's socket path only when it creates the context. If COLIMA_HOME changes later (or points at a
# missing directory, where Colima falls back to ~/.colima), docker fails with "no such file or directory".
# Does nothing unless the current socket is missing and the VM's socket exists elsewhere. Never fails the caller.
tinyolly_docker_context() {
  local ctx="${DOCKER_CONTEXT:-colima-${COLIMA_PROFILE:-tinyolly}}" cur vm home sock
  [ -z "${DOCKER_HOST:-}" ] || return 0                 # DOCKER_HOST overrides contexts
  case "$ctx" in colima-*) vm="${ctx#colima-}";; *) return 0;; esac
  cur=$(docker context inspect "$ctx" --format '{{.Endpoints.docker.Host}}' 2>/dev/null) || return 0
  case "$cur" in unix://*) [ ! -S "${cur#unix://}" ] || return 0;; *) return 0;; esac
  for home in "${COLIMA_HOME:-}" "$HOME/.colima"; do
    [ -n "$home" ] && [ -S "$home/$vm/docker.sock" ] || continue
    sock="unix://$home/$vm/docker.sock"
    docker context update "$ctx" --docker "host=$sock" >/dev/null 2>&1 || return 0
    echo "Fixed stale docker context $ctx: $cur -> $sock" >&2
    if [ -n "${COLIMA_HOME:-}" ] && [ ! -d "$COLIMA_HOME" ]; then
      echo "WARN: COLIMA_HOME=$COLIMA_HOME does not exist; remove that export from your shell profile (or restore the directory)." >&2
    fi
    return 0
  done
  return 0
}
