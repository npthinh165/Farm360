#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/Farm360"
source "$HOME/.virtualenvs/farm360/bin/activate"
export DJANGO_SETTINGS_MODULE=config.cloud_settings
# Database and media live outside Git. Back up before pulling or migrating.
python manage.py backup_database --output "$HOME/farm360-data/backups"
git pull --ff-only origin main
pip install --no-cache-dir -r requirements-cloud.txt
python manage.py migrate --noinput
python manage.py check --deploy
printf '\nUpdate prepared. Open PythonAnywhere Web tab and press Reload. Download and rotate backups periodically.\n'
