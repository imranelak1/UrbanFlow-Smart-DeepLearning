#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
if ! docker info >/dev/null 2>&1; then
  echo "Ouverture de Docker Desktop…"
  open -a Docker
  n=0
  until docker info >/dev/null 2>&1; do
    n=$((n+1))
    if [ "$n" -ge 60 ]; then
      echo "Docker ne répond pas encore. Relancez ce fichier quand Docker est prêt." >&2
      exit 1
    fi
    sleep 2
  done
fi
sh start.sh
open "http://127.0.0.1:${PORT:-8080}"
