#!/bin/sh
# Entrypoint de la imagen del backend SIGAT.
#
# Por defecto NO ejecuta migraciones: en Coolify lo recomendado es correr
# `alembic upgrade head` como pre-deployment command una vez por release. Así
# un reinicio, un escalado a varias réplicas o un rollback no compiten por la
# misma migración.
#
# RUN_MIGRATIONS=1 queda para:
#   * desarrollo local con una sola instancia,
#   * una instalación pequeña sin pre-deployment command,
#   * una ejecución manual puntual.
#
# Esta variable es la única excepción al prefijo SIGAT_: la lee este script,
# no la aplicación (la configuración Python usa SIGAT_DB_URL, no DATABASE_URL).
set -eu

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
    echo "==> alembic upgrade head"
    alembic upgrade head
fi

exec "$@"
