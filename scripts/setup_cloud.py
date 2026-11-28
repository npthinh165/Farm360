"""Create a private cloud config, independent of the repository and local demo DB."""
import argparse
import os
import re
import secrets
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--public-host', required=True)
p.add_argument('--origin-host', required=True)
a = p.parse_args()
for value in (a.public_host, a.origin_host):
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.[a-z]{2,}', value):
        p.error('Use hostname only, no https:// or slash.')
if a.public_host == a.origin_host:
    p.error('Public and origin hosts must differ.')
data = Path(os.environ.get('FARM360_DATA_DIR', str(Path.home() / 'farm360-data'))).expanduser().resolve()
data.mkdir(parents=True, exist_ok=True, mode=0o700)
(data / 'media').mkdir(exist_ok=True, mode=0o700)
config = data / 'production.env'
content = '\n'.join([
    'SECRET_KEY=' + secrets.token_urlsafe(64),
    'FARM360_PROXY_SECRET=' + secrets.token_urlsafe(48),
    'FARM360_PUBLIC_HOST=' + a.public_host,
    'FARM360_ORIGIN_HOST=' + a.origin_host,
    '# Optional Gmail SMTP: see HUONG_DAN_V13_1.md',
    'EMAIL_BACKEND=django.core.mail.backends.dummy.EmailBackend',
]) + '\n'
try:
    fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    p.error(f'{config} already exists; not overwritten. Edit manually if necessary.')
with os.fdopen(fd, 'w') as f:
    f.write(content)
print(f'Created {config}. Data remains outside Git. Copy only FARM360_PROXY_SECRET to the Worker secret.')
