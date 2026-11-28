import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone


class Command(BaseCommand):
    help = 'Sao lưu nhất quán SQLite cùng media; PostgreSQL dùng pg_dump theo tài liệu triển khai.'

    def add_arguments(self, parser):
        parser.add_argument('--output', default='backups', help='Thư mục lưu archive mới')

    def handle(self, *args, **options):
        db = settings.DATABASES['default']
        if db['ENGINE'] != 'django.db.backends.sqlite3':
            raise CommandError('Sử dụng pg_dump và sao lưu media cho PostgreSQL; xem docs/deployment.md.')
        target = Path(options['output']).resolve()
        target.mkdir(parents=True, exist_ok=True)
        archive = target / ('farm360-' + timezone.now().strftime('%Y%m%d-%H%M%S-%f') + '.zip')
        with tempfile.TemporaryDirectory() as temporary:
            snapshot = Path(temporary) / 'db.sqlite3'
            with closing(sqlite3.connect(str(db['NAME']))) as source, closing(sqlite3.connect(snapshot)) as destination:
                source.backup(destination)
            files = {'db.sqlite3': snapshot}
            if settings.MEDIA_ROOT.exists():
                for path in settings.MEDIA_ROOT.rglob('*'):
                    if path.is_file() and not path.is_symlink():
                        files['media/' + path.relative_to(settings.MEDIA_ROOT).as_posix()] = path
            hashes = {}
            with ZipFile(archive, 'x', ZIP_DEFLATED) as output:
                for name, path in files.items():
                    payload = path.read_bytes()
                    hashes[name] = hashlib.sha256(payload).hexdigest()
                    output.writestr(name, payload)
                output.writestr('manifest.json', json.dumps({'version': 1, 'created_at': timezone.now().isoformat(), 'sha256': hashes}))
        self.stdout.write(str(archive))
