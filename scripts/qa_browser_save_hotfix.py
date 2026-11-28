"""Browser DOM + real Django CSRF/POST regression on a disposable demo copy.
Chromium cannot open localhost in some sandboxes. The bridge below sends the
actual browser FormData to Django's request pipeline; it is NOT live-network E2E.
Requires playwright and a Chromium executable (CHROMIUM_PATH optional).
"""
import os, sys, sqlite3, tempfile, json
from pathlib import Path
from urllib.parse import urlsplit
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT)); os.chdir(ROOT)


def run(tmp):
    db=tmp/'demo.sqlite3'
    with sqlite3.connect(ROOT/'db.sqlite3') as source, sqlite3.connect(db) as target:
        source.backup(target)
    os.environ.update(SQLITE_PATH=str(db), DATABASE_URL='', DEBUG='true', ALLOWED_HOSTS='testserver,localhost,127.0.0.1', DJANGO_SETTINGS_MODULE='config.settings')
    import django; django.setup()
    from django.test import Client
    from django.contrib.auth import get_user_model
    from django.utils import timezone
    from farm.models import Operation, Batch, InventoryItem, Farm, FinanceCategory
    from playwright.sync_api import sync_playwright
    from farm.management.commands.seed_demo import DEMO_NAME
    farm=Farm.objects.get(name=DEMO_NAME)
    c=Client(enforce_csrf_checks=True); c.force_login(get_user_model().objects.get(username='demo_owner'))
    b=Batch.objects.get(farm=farm,code='GA-01'); target=Batch.objects.get(farm=farm,area__code='A4') if Batch.objects.filter(farm=farm,area__code='A4').count()==1 else Batch.objects.get(farm=farm,name__contains='Chuồng gà A4')
    whole=Batch.objects.get(farm=farm,code='GA-02')
    item=InventoryItem.objects.get(farm=farm,code='CAM'); cat=FinanceCategory.objects.filter(farm=farm,kind='income').first()
    init_b=b.current_quantity; init_item=item.quantity
    cases=[(f'/operations/new/transfer/?area={b.area_id}&modal=1&return_to=/livestock/areas/{b.area_id}/',{'batch':b.pk,'target_area':target.area_id,'quantity':'7'},'approve_now','transfer'),
           (f'/operations/new/animal_out/?batch={b.pk}&modal=1&return_to=/batches/{b.pk}/',{'batch':b.pk,'sale_method':'fixed','quantity':'3','amount':'7654321'},'approve_now','animal_out'),
           ('/finance/new/income/',{'batch':b.pk,'category':cat.pk,'amount':'987654'},'approve_now','income'),
           ('/operations/new/stock_in/',{'item':item.pk,'quantity':'11','unit_price':'10000'},'approve_now','stock_in'),
           ('/operations/new/stock_out/',{'item':item.pk,'quantity':'2'},'draft','stock_out'),
           (f'/operations/new/transfer/?area={whole.area_id}&modal=1&return_to=/livestock/areas/{whole.area_id}/',{'batch':whole.pk,'target_area':target.area_id,'whole_batch':True},'approve_now','transfer'),
           ('/operations/new/stock_out/',{'item':item.pk,'quantity':'3'},'submit','stock_out')]
    with ThreadPoolExecutor(max_workers=1) as worker, sync_playwright() as p:
        kwargs={'headless':True,'args':['--no-sandbox']}
        if os.getenv('CHROMIUM_PATH') or Path('/usr/bin/chromium').exists(): kwargs['executable_path']=os.getenv('CHROMIUM_PATH','/usr/bin/chromium')
        browser=p.chromium.launch(**kwargs)
        results=[]
        for idx,(path,values,action,kind) in enumerate(cases):
            if action=='submit': worker.submit(c.force_login,worker.submit(get_user_model().objects.get,username='demo_employee').result()).result()
            response=worker.submit(c.get,path).result(); assert response.status_code==200,(path,response.status_code)
            html=response.content.decode()
            import re
            html=re.sub(r'<script src="[^"]+" defer></script>','',html)
            html=re.sub(r'<link rel="stylesheet" href="[^"]+">','',html)
            # Explicit action regression with full query string; final case checks absent action fallback.
            expected='http://testserver'+path if idx!=4 else 'about:blank'
            if idx!=4: html=html.replace('<head>','<head><base href="http://testserver/">',1)
            else: html=re.sub(r'<form action="[^"]*" method="post" enctype=', '<form method="post" enctype=',html,count=1)
            page=browser.new_page(); page.set_default_timeout(5000); sent=[]
            def bridge(args):
                assert args['url']==expected,(args['url'],expected)
                fields=defaultdict(list)
                for k,v in args['fields']:fields[k].append(v)
                assert fields['action']==[action],fields['action']
                assert len(fields['token'])==1
                r=worker.submit(c.post,path,dict(fields),HTTP_X_REQUESTED_WITH='XMLHttpRequest').result()
                sent.append((r.status_code,dict(fields),r.content.decode() if r.status_code!=302 else r.url))
                if r.status_code==302: return {'status':200,'redirected':True,'url':'about:blank#done','text':'Done'}
                return {'status':r.status_code,'redirected':False,'url':expected,'text':r.content.decode(),'contentType':r.headers.get('Content-Type','')}
            page.expose_function('sendToDjango',bridge)
            page.evaluate('''window.fetch=async (url,opts={})=>{if(opts.method!=="POST") return new Response('{}',{status:200});const r=await window.sendToDjango({url:String(url),fields:Array.from(opts.body.entries())});return {ok:r.status>=200&&r.status<300,status:r.status,redirected:r.redirected,url:r.url,headers:new Headers({'Content-Type':r.contentType||'text/html'}),text:async()=>r.text,json:async()=>JSON.parse(r.text)};};''')
            page.set_content(html,wait_until="domcontentloaded"); page.add_style_tag(content=(ROOT/'static/farm/app.css').read_text()); page.add_script_tag(content=(ROOT/'static/farm/app.js').read_text()); page.add_script_tag(content=(ROOT/'static/farm/ux-v5.js').read_text()); form=page.locator('form[data-workflow-form]'); form.wait_for()
            # Verify the old JavaScript would address a RadioNodeList, not a URL.
            assert form.evaluate('(f)=>String(f.action)')=='[object RadioNodeList]'
            for name,value in values.items():
                field=form.locator(f'[name="{name}"]')
                if name=='whole_batch':field.check(force=True)
                elif name=='sale_method':form.locator(f'[name="sale_method"][value="{value}"]').locator("..").click()
                elif field.first.evaluate('(e)=>e.tagName')=='SELECT':
                    # Native combobox backing select; change dispatches actual UI logic.
                    field.select_option(str(value),force=True)
                else:field.fill(str(value))
            form.locator('[name=date]').fill(timezone.localdate().isoformat())
            button=form.locator(f'button[value={action}]'); button.click(); page.wait_for_timeout(350)
            if not sent: raise AssertionError((path,'No submit',form.evaluate('(f)=>Array.from(f.querySelectorAll(":invalid")).map(e=>[e.name,e.validationMessage])')))
            assert sent[-1][0]==302,(path,sent[-1][0],sent[-1][2][:3000])
            op=worker.submit(Operation.objects.get,idempotency_key=sent[-1][1]['token'][0]).result(); assert op.kind==kind and op.status==({'draft':'draft','submit':'pending','approve_now':'approved'}[action])
            results.append({'path':path,'action':action,'status':op.status,'browser_post':sent[-1][0]});page.close()
        browser.close()
    b.refresh_from_db();item.refresh_from_db();whole.refresh_from_db();assert b.current_quantity==init_b-10 and item.quantity==init_item+11 and whole.current_quantity==0
    print(json.dumps(results,ensure_ascii=False,indent=2));print('PASS: 7 browser submissions with CSRF and actual FormData; original demo unchanged.')

if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='farm360-hotfix-') as t:run(Path(t))
