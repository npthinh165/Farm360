import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Khôi phục archive vào bản sao tạm, kiểm tra checksum, quan hệ và đối chiếu số lượng đàn.'

    def add_arguments(self, parser):
        parser.add_argument('archive')
        parser.add_argument('--destination', help='Lưu database đã kiểm tra vào đường dẫn MỚI; không ghi đè database hiện có.')

    def handle(self, *args, **options):
        with ZipFile(options['archive']) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            for name, digest in manifest['sha256'].items():
                if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                    raise CommandError('Checksum sai: ' + name)
            data = archive.read('db.sqlite3')
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / 'restored.sqlite3'
            database.write_bytes(data)
            with closing(sqlite3.connect(database)) as connection:
                if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise CommandError('SQLite integrity_check thất bại.')
                if connection.execute('PRAGMA foreign_key_check').fetchall():
                    raise CommandError('Có liên kết dữ liệu không hợp lệ.')
                deltas = {}
                stock_deltas = {}
                for (raw,) in connection.execute("SELECT effects FROM farm_operation WHERE status='approved'"):
                    effects = json.loads(raw)
                    for key, value in effects.get('batches', {}).items():
                        deltas[key] = deltas.get(key, Decimal(0)) + Decimal(str(value))
                    for key, value in effects.get('inventory', {}).items():
                        stock_deltas[key] = stock_deltas.get(key, Decimal(0)) + Decimal(value['quantity'])
                for pk, initial, current in connection.execute('SELECT id, initial_quantity, current_quantity FROM farm_batch'):
                    if Decimal(str(initial)) + deltas.get(str(pk), Decimal(0)) != Decimal(str(current)):
                        raise CommandError('Số lượng đàn không khớp sổ giao dịch: ' + str(pk))
                for pk, current in connection.execute('SELECT id, quantity FROM farm_inventoryitem'):
                    if stock_deltas.get(str(pk), Decimal(0)) != Decimal(str(current)):
                        raise CommandError('Tồn kho không khớp sổ giao dịch: ' + str(pk))
                for issue, used, allocated, state in connection.execute('SELECT c.stock_issue_id, SUM(c.quantity), o.quantity, o.status FROM farm_carelog c JOIN farm_operation o ON o.id=c.stock_issue_id GROUP BY c.stock_issue_id'):
                    if state != 'approved' or Decimal(str(used)) > Decimal(str(allocated)):
                        raise CommandError('Nhật ký sử dụng không khớp phiếu cấp phát: ' + str(issue))
            if options.get('destination'):
                destination = Path(options['destination']).resolve()
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open('xb') as output:
                    output.write(data)
        self.stdout.write(self.style.SUCCESS('Đã khôi phục bản sao; checksum, toàn vẹn, liên kết, đàn, tồn kho và cấp phát đều khớp.'))
