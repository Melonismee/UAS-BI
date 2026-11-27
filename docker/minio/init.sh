#!/bin/sh
set -eu

: "${MINIO_ROOT_PASSWORD:?Run scripts/setup-minio.ps1 first}"
: "${NHG_MINIO_SECRET_KEY:?Run scripts/setup-minio.ps1 first}"

attempt=1
until mc alias set nhg "http://${NHG_MINIO_ENDPOINT}" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null 2>&1 && mc ls nhg >/dev/null 2>&1; do
    if [ "$attempt" -ge 30 ]; then
        echo 'MinIO tidak siap atau kredensial admin tidak cocok.' >&2
        exit 1
    fi
    sleep 3
    attempt=$((attempt + 1))
done

mc mb --ignore-existing "nhg/${NHG_MINIO_BUCKET}"
mc admin policy create nhg nhg-raw-access /opt/nhg/raw-policy.json
mc admin user add nhg "$NHG_MINIO_ACCESS_KEY" "$NHG_MINIO_SECRET_KEY"
if ! result=$(mc admin policy attach nhg nhg-raw-access --user "$NHG_MINIO_ACCESS_KEY" 2>&1); then
    case "$result" in
        *"no net effect"*) ;;
        *) printf '%s\n' "$result" >&2; exit 1 ;;
    esac
fi
