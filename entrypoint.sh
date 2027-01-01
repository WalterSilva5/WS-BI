#!/bin/sh
# Entrada do contêiner: aplica migrações, coleta estáticos com hash e inicia o Gunicorn.
set -eu

python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec "$@"
