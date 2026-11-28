"""Run HTTP QA against a temporary backup of the actual bundled demo SQLite database.
Usage: python scripts/qa_demo_v11.py (requests, openpyxl required). Never mutates source.
"""
import os, sys, sqlite3, tempfile, subprocess, time, socket, json
from pathlib import Path
from io import BytesIO
from decimal import Decimal
from uuid import uuid4
from html.parser import HTMLParser
from urllib.parse import urljoin
import requests
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));os.chdir(ROOT)

class Hidden(HTMLParser):
    def __init__(self,html):super().__init__();self.data={};self.feed(html)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='input' and a.get('type')=='hidden' and a.get('name'):self.data[a['name']]=a.get('value','')


def run(db):
    os.environ['SQLITE_PATH']=str(db);os.environ['DATABASE_URL']='';os.environ['DEBUG']='true';os.environ['ALLOWED_HOSTS']='127.0.0.1,localhost';os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
    import django;django.setup()
    from django.utils import timezone
    from django.db import connection
    from farm.models import Farm, Batch, Area, Operation, InventoryItem, Membership, CareTask, CareLog, Payroll, FinanceCategory, Species, Breed, Incident
    from farm.management.commands.seed_demo import DEMO_NAME,DEMO_PASSWORD,ACCOUNTS
    from farm.batch_history import active,history
    from farm.payroll import totals
    from farm.reporting import balance_rows
    farm=Farm.objects.get(name=DEMO_NAME);today=timezone.localdate().isoformat()
    assert Farm.objects.count()==1, 'QA expects the clean, bundled demo database.'
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}';results=[]
    log=db.parent/'http.log'
    with log.open('w') as stream:
        server=subprocess.Popen([sys.executable,'manage.py','runserver',f'127.0.0.1:{port}','--noreload'],stdout=stream,stderr=subprocess.STDOUT,env=os.environ.copy())
        try:
            for _ in range(80):
                try:
                    if requests.get(base+'/accounts/login/',timeout=1).status_code==200:break
                except requests.RequestException:time.sleep(.1)
            else:raise RuntimeError('Server did not start')
            def get(s,path,status=200):
                r=s.get(base+path,timeout=15,allow_redirects=False);assert r.status_code==status,(path,r.status_code,status);results.append(('GET',path,status));return r
            def login(username):
                s=requests.Session();r=get(s,'/accounts/login/');v=Hidden(r.text).data;v.update(username=username,password=DEMO_PASSWORD,login_method='account');r=s.post(base+'/accounts/login/',data=v,allow_redirects=False,timeout=15);assert r.status_code==302,(username,r.status_code);get(s,'/');return s
            def submit(s,path,data,status=302,form=True):
                values=Hidden(get(s,path).text).data if form else {'csrfmiddlewaretoken':s.cookies['csrftoken'],'_farm_context':farm.pk}
                values.update(data);r=s.post(base+path,data=values,timeout=15,allow_redirects=False);assert r.status_code==status,(path,r.status_code,status,r.text[:400]);results.append(('POST',path,status));return r
            sessions={name:login(name) for name,*_ in ACCOUNTS};owner=sessions['demo_owner'];mgr=sessions['demo_manager'];basic=sessions['demo_manager_basic'];emp=sessions['demo_employee']
            basic_pages=['/','/livestock/','/batches/','/batches/?tab=history','/livestock/layout/','/operations/','/operations/new/','/care/','/care/tasks/','/incidents/','/inventory/','/inventory/transactions/','/reports/','/reports/?tab=stock','/reports/?tab=care','/settings/','/accounts/profile/','/audit/']
            for name,s in sessions.items():
                for path in basic_pages:get(s,path)
                for path in ['/finance/','/reports/?tab=finance','/people/attendance/','/people/payroll/','/export/finance/']:
                    r=get(s,path,200 if name in ('demo_owner','demo_manager') else 403)
                    if path.startswith('/export/') and r.status_code==200:assert load_workbook(BytesIO(r.content)).sheetnames
                get(s,'/people/',403 if name.startswith('demo_employee') else 200)
            for path in ['/areas/','/species/','/breeds/','/fields/','/categories/','/farms/edit/','/farms/new/','/people/new/','/areas/new/','/batches/new/','/inventory/new/','/care/tasks/new/','/operations/new/animal_out/','/operations/new/transfer/','/operations/new/stock_in/','/operations/new/stock_out/','/finance/new/income/','/finance/new/expense/','/incidents/new/']:
                get(owner,path)
            by=lambda code:Batch.objects.get(farm=farm,code=code)
            item=InventoryItem.objects.get(farm=farm,code='CAM');b=by('GA-01');past=by('GA-OLD');other=by('CA-OLD');a=by('GA-02');initial=b.current_quantity
            r=get(owner,'/batches/');assert past.name not in r.text and other.name not in r.text
            r=get(owner,'/batches/?tab=history');assert past.name in r.text and other.name in r.text
            r=get(owner,f'/batches/{past.pk}/');assert '755.250.000' in r.text and 'Nhật ký chăm sóc' in r.text
            get(emp,f'/batches/{other.pk}/',404)
            # Sale by weight, replay identical POST with same token and verify only one income.
            path='/operations/new/animal_out/';token=str(uuid4());data={'token':token,'date':today,'batch':b.pk,'quantity':'100','unit':'kg','billing_quantity':'225.5','unit_price':'57000','sale_method':'unit_price','action':'approve_now'}
            submit(mgr,path,data);submit(mgr,path,data);b.refresh_from_db();assert b.current_quantity==initial-100
            op=Operation.objects.get(idempotency_key=token);assert op.amount==12853500 and op.financial_entries.count()==1
            # Basic manager cannot directly approve; draft -> submit -> manager approval.
            data={'date':today,'batch':b.pk,'quantity':'10','sale_method':'fixed','amount':'1000000','action':'approve_now'}
            submit(basic,path,data,403);data['action']='draft';submit(basic,path,data)
            op=Operation.objects.filter(batch=b,kind='animal_out',status='draft').get();submit(basic,f'/operations/{op.pk}/',{'action':'submit'});submit(mgr,f'/operations/{op.pk}/',{'action':'approve'});b.refresh_from_db();assert b.current_quantity==initial-110
            # Fixed whole flock sale, visible in history, then reverse both stock and finance.
            previous=a.current_quantity;submit(owner,f'/operations/new/animal_out/?batch={a.pk}',{'date':today,'batch':a.pk,'whole_batch':'on','sale_method':'fixed','amount':'123456789','action':'approve_now'})
            op=Operation.objects.filter(batch=a,kind='animal_out',sale_method='fixed').get();a.refresh_from_db();assert a.current_quantity==0 and op.amount==123456789 and op.financial_entries.get().amount==op.amount
            assert a.name not in get(owner,'/batches/').text;assert a.name in get(owner,'/batches/?tab=history').text
            submit(owner,f'/operations/{op.pk}/delete/',{},form=False);a.refresh_from_db();assert a.current_quantity==previous
            # Real care task and approval, one deduction.
            task=CareTask.objects.filter(batch=b,completed_at__isnull=True).get();start=item.quantity
            submit(emp,f'/operations/new/stock_out/?care=1&batch={b.pk}&task={task.pk}',{'date':today,'batch':b.pk,'item':item.pk,'task':task.pk,'quantity':'25','care_kind':'feeding','action':'submit'})
            op=Operation.objects.get(task=task);item.refresh_from_db();assert item.quantity==start
            for _ in range(2):submit(mgr,f'/operations/{op.pk}/',{'action':'approve'})
            item.refresh_from_db();assert item.quantity==start-25 and CareLog.objects.filter(stock_issue=op,task=task).count()==1
            submit(mgr,f'/care/tasks/{task.pk}/complete/',{},form=False);task.refresh_from_db();assert task.completed_at
            # Stock receipt and reversal, no duplicate cash.
            start=item.quantity;submit(owner,'/operations/new/stock_in/',{'date':today,'item':item.pk,'quantity':'10','purchase_total':'123456','auto_finance':'on','action':'approve_now'})
            op=Operation.objects.filter(item=item,kind='stock_in').latest('pk');item.refresh_from_db();assert item.quantity==start+10 and op.financial_entries.get().amount==123456
            submit(owner,f'/operations/{op.pk}/delete/',{},form=False);item.refresh_from_db();assert item.quantity==start
            # CRUD unused data, plus modify an existing herd date/name safely.
            submit(owner,'/areas/new/',{'name':'Chuồng QA mới','kind':'barn'});area=Area.objects.get(farm=farm,name='Chuồng QA mới')
            submit(owner,f'/areas/{area.pk}/edit/',{'name':'Chuồng QA sửa','kind':'barn'});area.refresh_from_db();assert area.name=='Chuồng QA sửa'
            submit(owner,f'/areas/{area.pk}/delete/',{},form=False);assert not Area.objects.filter(pk=area.pk).exists()
            species=Species.objects.get(farm=farm,name='Gà');breed=Breed.objects.get(farm=farm,species=species,name='Gà ri');submit(owner,'/batches/new/',{'name':'Đàn QA tạm','area':b.area_id,'species':species.pk,'breed':breed.pk,'start_date':today,'initial_quantity':'0'})
            qa=Batch.objects.get(farm=farm,name='Đàn QA tạm');submit(owner,f'/batches/{qa.pk}/edit/',{'name':'Đàn QA đã sửa','breed':breed.pk,'start_date':today});qa.refresh_from_db();assert qa.name=='Đàn QA đã sửa';submit(owner,f'/batches/{qa.pk}/delete/',{},form=False);assert not Batch.objects.filter(pk=qa.pk).exists()
            submit(owner,'/incidents/new/',{'batch':b.pk,'title':'Sự cố QA','severity':'medium','status':'open','affected_quantity':'10'});incident=Incident.objects.get(farm=farm,title='Sự cố QA');submit(owner,f'/incidents/{incident.pk}/edit/',{'batch':b.pk,'title':'Sự cố QA đã xử lý','severity':'low','status':'resolved','resolution':'Đã kiểm tra','affected_quantity':'10'});incident.refresh_from_db();assert incident.status=='resolved';submit(owner,f'/incidents/{incident.pk}/delete/',{},form=False)
            # Payroll: exact computed amount and idempotent payment.
            payroll=Payroll.objects.filter(farm=farm,paid_at__isnull=True).first();net=totals(payroll).net
            get(owner,'/people/payroll/')
            for _ in range(2):submit(owner,f'/people/payroll/{payroll.pk}/pay/',{},form=False)
            payroll.refresh_from_db();assert payroll.paid_at and payroll.payment.amount==net
            # Finance and exports; compare current ledger quantity to initial + all approved deltas.
            for path in ['/export/batches/','/export/batches/?tab=history','/export/finance/','/export/inventory/','/export/payroll/','/export/reports/?tab=finance']:
                r=get(owner,path);assert load_workbook(BytesIO(r.content)).sheetnames
            ops=Operation.objects.filter(farm=farm,status='approved');approved=list(ops)
            for herd in Batch.objects.filter(farm=farm):assert herd.current_quantity==herd.initial_quantity+sum((Decimal(o.effects.get('batches',{}).get(str(herd.pk),'0')) for o in approved),Decimal(0)),herd.name
            for stock in InventoryItem.objects.filter(farm=farm):assert stock.quantity==sum((Decimal(o.effects.get('inventory',{}).get(str(stock.pk),{}).get('quantity','0')) for o in approved),Decimal(0)),stock.name
            for sale in ops.filter(kind='animal_out',auto_finance=True,correction_of__isnull=True):assert sale.financial_entries.filter(correction_of__isnull=True).count()==1 and sale.financial_entries.filter(correction_of__isnull=True).get().amount==sale.amount
            with connection.cursor() as cur:cur.execute('PRAGMA integrity_check');assert cur.fetchone()[0]=='ok';cur.execute('PRAGMA foreign_key_check');assert not cur.fetchall()
            print(json.dumps({'http_checks':len(results),'get':sum(x[0]=='GET' for x in results),'post':sum(x[0]=='POST' for x in results),'all_passed':True,'checks':results},ensure_ascii=False,indent=2))
        finally:
            server.terminate();server.wait(timeout=10)

if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='farm360-demo-qa-') as tmp:
        target=Path(tmp)/'qa.sqlite3'
        with sqlite3.connect(ROOT/'db.sqlite3') as source, sqlite3.connect(target) as dest:source.backup(dest)
        run(target)
