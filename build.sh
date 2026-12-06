#!/usr/bin/env bash
# exit on error
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
if [ "${RUN_MIGRATIONS_ON_BUILD:-true}" = "true" ]; then
  python manage.py migrate --noinput
else
  echo "Skipping automatic migrations during build (RUN_MIGRATIONS_ON_BUILD=${RUN_MIGRATIONS_ON_BUILD})."
fi
