"""Persistent Django origin for Farm360 V13.1. Never use this for local development."""
import os
import re
from pathlib import Path
from dotenv import load_dotenv

DATA_DIR = Path(os.environ.get('FARM360_DATA_DIR', str(Path.home() / 'farm360-data'))).expanduser().resolve()
load_dotenv(DATA_DIR / 'production.env', override=False)
# The cloud profile fails closed, even if a development .env is present.
for key in ('SECRET_KEY', 'FARM360_PROXY_SECRET', 'FARM360_PUBLIC_HOST', 'FARM360_ORIGIN_HOST'):
    if not os.environ.get(key):
        raise RuntimeError(f'Missing {key}; run scripts/setup_cloud.py first.')
if len(os.environ['SECRET_KEY']) < 50 or len(os.environ['FARM360_PROXY_SECRET']) < 40:
    raise RuntimeError('Production secrets are too short.')
for key in ('FARM360_PUBLIC_HOST', 'FARM360_ORIGIN_HOST'):
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.[a-z]{2,}', os.environ[key]):
        raise RuntimeError(f'Invalid hostname: {key}')
os.environ['DEBUG'] = 'false'
os.environ['DATABASE_URL'] = ''
os.environ['SQLITE_PATH'] = str(DATA_DIR / 'db.sqlite3')
os.environ['ALLOWED_HOSTS'] = os.environ['FARM360_PUBLIC_HOST']
os.environ['CSRF_TRUSTED_ORIGINS'] = 'https://' + os.environ['FARM360_PUBLIC_HOST']
from .settings import *  # noqa: F403,E402

DEBUG = False
FARM360_PROXY_SECRET = os.environ['FARM360_PROXY_SECRET']
FARM360_PUBLIC_HOST = os.environ['FARM360_PUBLIC_HOST']
FARM360_ORIGIN_HOST = os.environ['FARM360_ORIGIN_HOST']
ALLOWED_HOSTS = [FARM360_PUBLIC_HOST]
CSRF_TRUSTED_ORIGINS = ['https://' + FARM360_PUBLIC_HOST]
MEDIA_ROOT = DATA_DIR / 'media'
MIDDLEWARE = ['config.cloud_proxy.TrustedWorkerMiddleware', *MIDDLEWARE]
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FARM360_VERIFIED_HTTPS', 'https')
USE_X_FORWARDED_HOST = False
USE_X_FORWARDED_PORT = False
SECURE_SSL_REDIRECT = True
EMAIL_TIMEOUT = 15
# Do not print password-reset tokens to production server logs. Configure Gmail SMTP separately.
if EMAIL_BACKEND == 'django.core.mail.backends.console.EmailBackend':
    EMAIL_BACKEND = 'django.core.mail.backends.dummy.EmailBackend'
