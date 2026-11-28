"""V3 browser audit. Only the isolated fictional QA database/server is permitted."""
import json
import os
from pathlib import Path
from time import perf_counter
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent.parent
URL=os.getenv('FARM360_QA_URL','http://127.0.0.1:8001')
PASSWORD=os.environ['FARM360_QA_PASSWORD']
assert ':8001' in URL, 'Use the isolated QA server, never the live farm database.'
OUT=ROOT/'docs'/'uiux-after'
OUT.mkdir(exist_ok=True,parents=True)
results=[]
errors=[]
failures=[]


def record(name, fn):
    try:
        fn()
        results.append({'check':name,'status':'PASS'})
    except Exception as error:
        failures.append({'check':name,'error':str(error)[:1500]})
        results.append({'check':name,'status':'FAIL'})


with sync_playwright() as p:
    for engine in ['chromium','firefox']:
        browser=(p.chromium.launch(executable_path=os.getenv('BROWSER_EXECUTABLE',r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'),headless=True)
            if engine=='chromium' else p.firefox.launch(headless=True))
        context=browser.new_context(viewport={'width':1440,'height':900},locale='vi-VN',timezone_id='Asia/Ho_Chi_Minh')
        page=context.new_page()
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('response',lambda response:errors.append('Asset HTTP '+str(response.status)+' '+response.url) if '/static/' in response.url and response.status>=400 else None)

        def login(username='owner',method='account',identifier=None):
            context.clear_cookies()
            page.goto(URL+'/accounts/login/')
            page.locator(f'[name=login_method][value={method}]').check(force=True)
            page.locator('#id_username').fill(identifier or username)
            page.locator('#id_password').fill(PASSWORD)
            page.locator('button[type=submit]').click()
            page.wait_for_url(lambda url:'/accounts/login/' not in url)

        def no_overflow():
            dims=page.evaluate('({width:innerWidth,scroll:document.documentElement.scrollWidth})')
            assert dims['scroll']<=dims['width']+1,dims

        for width in [320,360,390,768,1024,1280,1440]:
            page.set_viewport_size({'width':width,'height':900 if width>=768 else 844})
            page.goto(URL+'/accounts/login/')
            record(f'{engine}: login layout {width}',no_overflow)
            assert page.locator('.brandplate img').evaluate('(img)=>img.complete && img.naturalWidth>0')
            if width in [390,1440]:
                for method in ['account','phone','employee']:
                    page.locator(f'[name=login_method][value={method}]').check(force=True)
                    page.screenshot(path=str(OUT/f'{engine}-login-{method}-{width}.png'),full_page=True)
        page.set_viewport_size({'width':390,'height':844})
        page.locator('#id_password').fill('noncredential-test')
        page.locator('[data-toggle-password]').click()
        assert page.locator('#id_password').get_attribute('type')=='text'
        page.locator('[data-toggle-password]').click()
        assert page.locator('#id_password').get_attribute('type')=='password'
        page.locator('#id_password').fill('')

        for method,identifier in [('account','owner'),('account','employee-uiux@example.test'),('phone','0900000001'),('employee','employee')]:
            record(f'{engine}: login {method} {"email" if "@" in identifier else "identifier"}',lambda m=method,i=identifier:login(method=m,identifier=i))

        for role in ['owner','manager','employee']:
            login(role)
            routes=['/','/batches/','/operations/new/','/operations/new/loss/?batch=1','/reports/','/reports/?tab=stock','/reports/?tab=care','/settings/','/care/new/?batch=1','/incidents/new/']
            if role=='owner':routes+=['/reports/?tab=finance','/operations/?group=finance','/people/','/people/new/']
            for width in [320,360,390,768,1024,1280,1440]:
                page.set_viewport_size({'width':width,'height':720 if width==1280 else 900 if width>=768 else 844})
                for route in routes:
                    response=page.goto(URL+route)
                    assert response.status==200,(role,route,response.status)
                    record(f'{engine}: {role} {route} layout {width}',no_overflow)
                    if width>=768:
                        record(f'{engine}: {role} {route} active {width}',lambda: (lambda count: None if count==1 else (_ for _ in ()).throw(AssertionError(count)))(page.locator('.nav-primary.is-active').count()))
                    if width in [390,1440]:
                        name=route.strip('/').replace('/','-').replace('?','-').replace('=','-').replace('&','-') or 'dashboard'
                        page.screenshot(path=str(OUT/f'{engine}-{role}-{width}-{name}.png'),full_page=True)
                if role=='owner' and width in [1280,1440]:
                    page.goto(URL+'/')
                    box=page.locator('.finance-panel').bounding_box()
                    record(f'{engine}: finance first viewport {width}',lambda: (lambda b:None if b['y']+b['height']<=page.viewport_size['height'] else (_ for _ in ()).throw(AssertionError(b)))(box))

        login('owner')
        page.set_viewport_size({'width':1024,'height':720})
        page.goto(URL+'/batches/?status=active&page=2')
        page.locator('#sidebar-toggle').click()
        state=page.locator('body').get_attribute('class')
        page.reload()
        assert ('sidebar-collapsed' in state)==('sidebar-collapsed' in page.locator('body').get_attribute('class'))
        assert 'page=2' in page.url
        page.screenshot(path=str(OUT/f'{engine}-sidebar-1024.png'),full_page=True)
        page.set_viewport_size({'width':390,'height':844})
        page.goto(URL+'/batches/')
        page.locator('#menu-toggle').click()
        assert page.locator('#menu-toggle').get_attribute('aria-expanded')=='true'
        page.keyboard.press('Escape')
        assert page.locator('#menu-toggle').get_attribute('aria-expanded')=='false'
        page.locator('[data-toggle-filters]').click()
        assert page.locator('#advanced-filters').is_visible()
        page.locator('#filter-status').select_option('active')
        page.get_by_role('button',name='Lọc dữ liệu',exact=True).click()
        page.get_by_role('link',name='Xóa bộ lọc',exact=True).click()
        assert 'status=' not in page.url
        results.append({'check':engine+': drawer Escape, filter/reset and persisted sidebar','status':'PASS'})
        for user in ['qa_unassigned','qa_newowner']:
            login(user)
            page.screenshot(path=str(OUT/f'{engine}-{user}-390.png'),full_page=True)
            record(engine+': '+user+' layout',no_overflow)
        login('manager')
        response=page.goto(URL+'/people/new/')
        assert response.status==403
        page.screenshot(path=str(OUT/f'{engine}-403-390.png'),full_page=True)
        context.close();browser.close()

report={'results':results,'failures':failures,'javascript_or_asset_errors':errors,'screenshots':len(list(OUT.glob('*.png')))}
(OUT/'browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'checks':len(results),'failed':len(failures),'browser_errors':len(errors)},ensure_ascii=False))
if failures or errors:
    print(json.dumps(failures[:12],ensure_ascii=False))
    raise SystemExit(1)
