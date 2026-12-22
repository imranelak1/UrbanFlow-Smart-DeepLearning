#!/bin/sh
# Démarrage local. Docker construit les applications, y compris les tests Java.
set -eu
cd "$(dirname "$0")"
if ! docker compose version >/dev/null 2>&1; then
  echo "Docker avec Compose v2 est nécessaire. Installez ou ouvrez Docker Desktop." >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Le moteur Docker est arrêté. Démarrez Docker Desktop puis relancez ce script." >&2
  exit 1
fi
umask 077
if [ ! -f .env ]; then
  # Une copie décompressée reçoit son volume propre, sans reprendre celui d'une autre copie.
  suffix=$(od -An -N5 -tx1 /dev/urandom | tr -d ' \n')
  printf 'COMPOSE_PROJECT_NAME=urbanflow-%s\n' "$suffix" >.env
fi
# Un fichier .env plus ancien garde ses secrets et reçoit seulement ceux qui manquent.
[ -z "$(tail -c 1 .env)" ] || echo >>.env
for var in DB_PASSWORD NETWORK_PASSWORD TRAFFIC_PASSWORD FORECAST_PASSWORD ALERT_PASSWORD RABBITMQ_PASSWORD; do
  if ! grep -q "^$var=" .env; then
    secret=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
    printf '%s=%s\n' "$var" "$secret" >>.env
  fi
done
# Les volumes créés avant alert-service n'ont pas encore son rôle ni son schéma. Le script SQL est répétable.
docker compose up -d --wait --wait-timeout 120 postgres
docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U postgres -d urbanflow \
  -f /docker-entrypoint-initdb.d/02-alerts.sql
docker compose up -d --build --wait --wait-timeout 300
echo "UrbanFlow Smart  http://127.0.0.1:${PORT:-8080}"
