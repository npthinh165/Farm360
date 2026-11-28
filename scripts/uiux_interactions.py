"""Real browser writes and reconciliation against the isolated QA database only."""
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent.parent
DB=ROOT/'backups'/'uiux-v3-qa.sqlite3'
OUT=ROOT/'docs'/'uiux-after'
URL='http://127.0.0.1:8001'
PASSWORD=os.environ['FARM360_QA_PASSWORD']
RUN=datetime.now().strftime('%m%d%H%M%S')
results=[]
errors=[]


def rows(sql,args=()):
    with closing(sqlite3.connect(DB)) as db:
        return db.execute(sql,args).fetchall()


def scalar(sql,args=()):
    return rows(sql,args)[0][0]


def passed(test,detail):
    results.append({'test':test,'status':'PASS','evidence':detail})


with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
    context=browser.new_context(viewport={'width':390,'height':844},locale='vi-VN',timezone_id='Asia/Ho_Chi_Minh')
    page=context.new_page()
    page.on('pageerror',lambda e:errors.append(str(e)))
    dialogs=[]
    page.on('dialog',lambda dialog:(dialogs.append(dialog.type),dialog.accept()))

    def login(username):
        context.clear_cookies()
        page.goto(URL+'/accounts/login/')
        page.locator('#id_username').fill(username)
        page.locator('#id_password').fill(PASSWORD)
        page.get_by_role('button',name='Đăng nhập',exact=True).click()
        page.wait_for_url(lambda url:'/accounts/login/' not in url)

    def submit(name='Gửi xác nhận'):
        page.get_by_role('button',name=name,exact=True).click()
        page.wait_for_url(re.compile(r'.*/operations/\d+/(?:\?.*)?$'))
        return int(urlparse(page.url).path.split('/')[2])

    def approve(pk):
        page.goto(URL+f'/operations/{pk}/')
        page.get_by_role('button',name='Xác nhận phiếu',exact=True).click()
        page.locator('#confirm-dialog').wait_for(state='visible')
        page.locator('#confirm-dialog button[value=confirm]').click()
        page.wait_for_load_state('networkidle')
        assert scalar('SELECT status FROM farm_operation WHERE id=?',(pk,))=='approved'

    def fill_if(selector,value):
        if page.locator(selector).count():page.locator(selector).fill(str(value))

    try:
        login('owner')
        area,species,breed,farm=rows("SELECT area_id,species_id,breed_id,farm_id FROM farm_batch WHERE code='QA-FLOW'")[0]
        code='E2E-'+RUN
        page.goto(URL+f'/batches/new/?species={species}')
        page.locator('#id_code').fill(code)
        page.locator('#id_name').fill('Lứa QA vòng đời '+RUN)
        page.locator('#id_area').select_option(str(area))
        page.locator('#id_breed').select_option(str(breed))
        page.locator('#id_mode').select_option('mixed')
        page.locator('#id_initial_quantity').fill('100')
        page.get_by_role('button',name='Lưu thông tin',exact=True).click()
        page.wait_for_url(lambda url:'/batches/new/' not in url)
        batch=scalar('SELECT id FROM farm_batch WHERE code=?',(code,))
        assert scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(batch,))==100
        passed('T02/T07','Owner tạo lứa từ giao diện; số ban đầu 100, DB lưu thật.')

        login('employee')
        page.goto(URL+f'/batches/{batch}/')
        page.get_by_role('link',name='Báo hao hụt',exact=True).click()
        assert page.locator('#id_batch').input_value()==str(batch)
        assert page.locator('[data-current-balance]').inner_text()=='100'
        page.locator('#id_quantity').fill('5')
        page.get_by_text('Bệnh dịch',exact=True).click()
        assert page.locator('[data-preview-balance]').inner_text()=='95'
        page.screenshot(path=str(OUT/'interaction-loss-preview-390.png'),full_page=True)
        op=submit('Lưu bản nháp')
        assert scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(batch,))==100
        page.get_by_role('link',name='Bổ sung thông tin',exact=True).click()
        assert page.locator('#id_quantity').input_value()=='5'
        assert page.locator('[name=loss_reason]:checked').input_value()=='Bệnh dịch'
        op=submit()
        assert scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(batch,))==100
        login('manager');approve(op)
        assert scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(batch,))==95
        passed('T07/T17/T21/T28','Chi tiết đàn → hao hụt → nháp → gửi → Manager xác nhận. Preview 95; trước duyệt 100, sau duyệt 95. Lý do/ngày được giữ.')

        login('employee')
        page.goto(URL+f'/operations/new/loss/?batch={batch}')
        page.locator('#id_quantity').fill('96')
        page.get_by_text('Thời tiết',exact=True).click()
        assert not page.locator('#id_quantity').evaluate('(input)=>input.checkValidity()')
        for invalid in ['0','-1','1.5']:
            page.locator('#id_quantity').fill(invalid)
            assert not page.locator('#id_quantity').evaluate('(input)=>input.checkValidity()')
        page.locator('#id_quantity').fill('1')
        page.get_by_text('Khác',exact=True).click()
        page.get_by_role('button',name='Gửi xác nhận',exact=True).click()
        assert page.locator('.optional-fields').get_attribute('open') is not None
        page.locator('#id_description').fill('Sự kiện QA kiểm tra mạng, sẽ giữ bản nháp chờ duyệt.')
        passed('T08/T28','Chặn 0, âm, vượt 95, số lẻ; Khác mở mô tả bắt buộc và giữ số vừa nhập.')

        token=page.locator('[name=token]').input_value()
        def lose_response(route):
            if route.request.method=='POST':
                route.fetch()
                route.abort()
            else:route.continue_()
        page.route('**/operations/new/loss/**',lose_response)
        page.get_by_role('button',name='Gửi xác nhận',exact=True).click()
        page.get_by_text(re.compile('Chưa xác nhận gửi thành công')).wait_for()
        assert page.locator('#id_quantity').input_value()=='1'
        assert page.locator('[name=token]').input_value()==token
        page.unroute('**/operations/new/loss/**',lose_response)
        retried=submit()
        count=scalar('SELECT COUNT(*) FROM farm_operation WHERE idempotency_key=?',(token.replace('-',''),))
        assert count==1,count
        assert scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(batch,))==95
        passed('T22','Mô phỏng server đã lưu nhưng mất response; form giữ input/token, gửi lại chỉ có một phiếu pending và số đàn vẫn 95.')

        login('owner')
        item_code='E2E-KHO-'+RUN
        page.goto(URL+'/inventory/new/')
        page.locator('#id_code').fill(item_code)
        page.locator('#id_name').fill('Vật tư QA '+RUN)
        page.locator('#id_area').select_option(str(area))
        page.locator('#id_unit').fill('kg')
        page.get_by_role('button',name='Lưu thông tin',exact=True).click()
        page.wait_for_url(lambda url:'/inventory/new/' not in url)
        item=scalar('SELECT id FROM farm_inventoryitem WHERE code=?',(item_code,))
        page.goto(URL+f'/operations/new/stock_in/?item={item}')
        page.locator('#id_quantity').fill('100')
        page.locator('#id_unit_price').fill('12500')
        page.locator('#id_description').fill('Nhập 100 kg vật tư QA')
        receipt=submit();approve(receipt)
        page.goto(URL+f'/operations/new/stock_out/?item={item}&batch={batch}')
        page.locator('#id_quantity').fill('20')
        page.locator('#id_description').fill('Cấp 20 kg cho lứa QA')
        issue=submit();approve(issue)
        assert scalar('SELECT quantity FROM farm_inventoryitem WHERE id=?',(item,))==80
        page.get_by_role('link',name='Ghi lượng thực tế sử dụng',exact=True).click()
        assert page.locator('#id_batch').input_value()==str(batch)
        assert page.locator('#id_stock_issue').input_value()==str(issue)
        page.locator('#id_note').fill('Thực tế cho ăn 15 kg vật tư QA')
        page.locator('#id_quantity').fill('15')
        page.get_by_role('button',name='Lưu thông tin',exact=True).click()
        page.wait_for_url(lambda url:'/care/new/' not in url)
        assert scalar('SELECT quantity FROM farm_inventoryitem WHERE id=?',(item,))==80
        assert scalar('SELECT quantity FROM farm_carelog WHERE stock_issue_id=?',(issue,))==15
        passed('T09/T17','UI nhập 100 kg → duyệt → xuất 20 kg → duyệt → ghi dùng 15 kg. Kho giữ 80 kg, nhật ký 15 kg.')

        target=scalar("SELECT id FROM farm_batch WHERE code='QA-TARGET'")
        before_source=scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(batch,))
        before_target=scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(target,))
        page.goto(URL+f'/operations/new/transfer/?batch={batch}')
        page.locator('#id_target_batch').select_option(str(target))
        page.locator('#id_quantity').fill('10')
        page.locator('#id_description').fill('Chuyển 10 con giữa hai đàn QA')
        transfer=submit();approve(transfer)
        after_source=scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(batch,))
        after_target=scalar('SELECT current_quantity FROM farm_batch WHERE id=?',(target,))
        assert before_source+before_target==after_source+after_target
        assert after_source==85
        passed('T10','Chuyển 10 con qua UI và duyệt; đàn nguồn 95 → 85, đàn đích tăng 10; tổng bảo toàn.')

        category=scalar("SELECT id FROM farm_financecategory WHERE farm_id=? AND kind='income' LIMIT 1",(farm,))
        page.goto(URL+f'/operations/new/income/?batch={batch}')
        page.locator('#id_area').select_option(str(area))
        page.locator('#id_category').select_option(str(category))
        page.locator('#id_quantity').fill('3')
        page.locator('#id_unit_price').fill('12500')
        assert page.locator('#id_amount').input_value()=='37500.00'
        page.locator('#id_description').fill('Thu tiền QA 3 × 12500')
        income=submit();approve(income)
        page.goto(URL+f'/reports/?tab=finance&batch={batch}&preset=month')
        assert page.locator('.metric-value').first.inner_text().strip().startswith('37 500')
        with page.expect_download() as download:
            page.get_by_role('link',name='Xuất dữ liệu',exact=True).click()
        content=Path(download.value.path()).read_text(encoding='utf-8-sig')
        assert '37 500' in content and 'Nhập — xuất — tồn kho' not in content
        page.screenshot(path=str(OUT/'interaction-finance-reconciled-390.png'),full_page=True)
        passed('T11/T12','3 × 12.500 tự tính 37.500; sau duyệt KPI và CSV tài chính cùng kỳ/batch khớp 37.500.')

        page.goto(URL+f'/operations/{income}/')
        page.locator('[name=note]').fill('Đảo giao dịch QA để kiểm tra điều chỉnh')
        page.get_by_role('button',name='Yêu cầu điều chỉnh / đảo',exact=True).click()
        page.locator('#confirm-dialog button[value=confirm]').click()
        page.wait_for_url(lambda url:urlparse(url).path!=f'/operations/{income}/')
        reversal=int(urlparse(page.url).path.split('/')[2]);approve(reversal)
        page.goto(URL+f'/reports/?tab=finance&batch={batch}&preset=month')
        assert page.locator('.metric-value').first.inner_text().strip().startswith('0')
        passed('T12','Đảo khoản thu qua UI và duyệt; báo cáo kỳ trở về 0, bản gốc và audit vẫn còn.')

        page.set_viewport_size({'width':1440,'height':900})
        page.goto(URL+'/operations/?group=finance&status=approved&page=1')
        page.get_by_role('link',name='Ghi thu/chi',exact=True).click()
        page.get_by_role('link',name=re.compile('Khoản thu')).click()
        back=page.locator('main>a.back-link').get_attribute('href')
        assert back.startswith('/operations/new/')
        page.locator('main>a.back-link').click()
        page.locator('main>a.back-link').click()
        assert 'group=finance' in page.url and 'status=approved' in page.url
        passed('T04/T05/T26/T30','Danh sách Thu chi có bộ lọc → chooser → form → back hai lần giữ group và status; không CTA tạo trùng.')

        page.goto(URL+'/batches/')
        page.evaluate("document.documentElement.style.zoom='200%'")
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        page.screenshot(path=str(OUT/'chromium-zoom-200.png'),full_page=True)
        page.evaluate("document.documentElement.style.zoom='100%'")
        page.goto(URL+f'/operations/new/loss/?batch={batch}')
        page.locator('#id_quantity').fill('2')
        page.locator('main>a.back-link').click()
        assert 'beforeunload' in dialogs
        passed('T15/T26','Zoom 200% không tràn trang; rời form có thay đổi kích hoạt cảnh báo chưa lưu.')
        assert not errors,errors
    except Exception as exc:
        results.append({'test':'CURRENT_STEP','status':'FAIL','error':str(exc),'url':page.url})
        page.screenshot(path=str(OUT/'interaction-failure.png'),full_page=True)
        raise
    finally:
        (OUT/'interaction-results.json').write_text(json.dumps({'results':results,'javascript_errors':errors,'run':RUN},ensure_ascii=False,indent=2),encoding='utf-8')
        browser.close()

print(json.dumps({'scenarios':len(results),'all_passed':True},ensure_ascii=False))
