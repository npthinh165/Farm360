import io
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings


class BackupTests(SimpleTestCase):
    def test_snapshot_restore_does_not_replace_live_database(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / 'live.sqlite3'
            with closing(sqlite3.connect(database)) as connection:
                connection.executescript('''
                    CREATE TABLE farm_operation(id INTEGER PRIMARY KEY, effects TEXT, status TEXT, quantity NUMERIC);
                    CREATE TABLE farm_batch(id INTEGER PRIMARY KEY, initial_quantity NUMERIC, current_quantity NUMERIC);
                    CREATE TABLE farm_inventoryitem(id INTEGER PRIMARY KEY, quantity NUMERIC);
                    CREATE TABLE farm_carelog(stock_issue_id INTEGER, quantity NUMERIC);
                    INSERT INTO farm_batch VALUES (1,100,95);
                    INSERT INTO farm_inventoryitem VALUES (1,50);
                ''')
                connection.execute('INSERT INTO farm_operation VALUES (1,?,?,?)',
                    (json.dumps({'batches': {'1': '-5'}, 'inventory': {'1': {'quantity': '50'}}}), 'approved', 50))
                connection.commit()
            with override_settings(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(database)}}, MEDIA_ROOT=root/'media'):
                call_command('backup_database', output=str(root/'backups'), stdout=io.StringIO())
            archive = next((root/'backups').glob('*.zip'))
            destination = root/'restored.sqlite3'
            call_command('verify_backup', str(archive), destination=str(destination), stdout=io.StringIO())
            self.assertTrue(destination.exists())
            with closing(sqlite3.connect(destination)) as connection:
                self.assertEqual(connection.execute('SELECT current_quantity FROM farm_batch').fetchone()[0], 95)
            with self.assertRaises(FileExistsError):
                call_command('verify_backup', str(archive), destination=str(destination), stdout=io.StringIO())
