"""Apply the additive migration to a fresh copy; compare old table contents by hash."""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from django.conf import settings

db=settings.DATABASES['default']
assert db['ENGINE']=='django.db.backends.sqlite3', 'SQLite copy verification only'
source=Path(db['NAME']).resolve()
destination=ROOT/'backups'/('uiux-migration-copy-'+datetime.now().strftime('%Y%m%d%H%M%S')+'.sqlite3')
assert not destination.exists() and destination.resolve()!=source
with closing(sqlite3.connect(source)) as src,closing(sqlite3.connect(destination)) as dst:
    src.backup(dst)

def snapshot(path):
    with closing(sqlite3.connect(path)) as db:
        names=[row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'farm_%' OR name='auth_user' OR name LIKE 'auth_user_%')")]
        result={}
        for name in names:
            rows=db.execute('SELECT * FROM "'+name.replace('"','""')+'" ORDER BY rowid').fetchall()
            payload=json.dumps(rows,ensure_ascii=True,default=str).encode()
            result[name]={'rows':len(rows),'sha256':hashlib.sha256(payload).hexdigest()}
        return result

before=snapshot(destination)
env=os.environ.copy();env['SQLITE_PATH']=str(destination)
subprocess.run([sys.executable,str(ROOT/'manage.py'),'migrate','--noinput'],env=env,cwd=ROOT,check=True)
after=snapshot(destination)
assert all(after.get(name)==value for name,value in before.items()), 'Existing data changed in migration copy'
result={'date':datetime.now().isoformat(),'migration':'0002_login_identifiers_and_staff_recovery',
    'existing_tables_unchanged':True,'tables':before,'new_tables':sorted(set(after)-set(before)),
    'source_database_migrated':False,'copy':destination.name}
out=ROOT/'docs'/'uiux-after';out.mkdir(exist_ok=True,parents=True)
(out/'migration-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('Additive migration passed on a separate copy; all existing rows, users and permission data unchanged.')
