"""Use an isolated Edge/Chromium browser against the local seeded farm.

FARM360_DEMO_PASSWORD is required; the script never writes the password.
"""
import json
import os
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = os.getenv('FARM360_URL', 'http://127.0.0.1:8000')
PASSWORD = os.environ['FARM360_DEMO_PASSWORD']
OUT = ROOT / 'docs' / 'screenshots'
OUT.mkdir(parents=True, exist_ok=True)
results = []


with sync_playwright() as engine:
    executable = os.getenv('BROWSER_EXECUTABLE', r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
    browser = engine.chromium.launch(executable_path=executable, headless=True)
    context = browser.new_context(viewport={'width': 1440, 'height': 1000}, locale='vi-VN')
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def sign_in(username):
        context.clear_cookies()
        page.goto(URL + '/accounts/login/')
        page.locator('#id_username').fill(username)
        page.locator('#id_password').fill(PASSWORD)
        page.locator('button[type=submit]').click()
        page.wait_for_url(URL + '/')

    for width in [360, 390, 768, 1024, 1440]:
        page.set_viewport_size({'width': width, 'height': 1000})
        page.goto(URL + '/accounts/login/')
        assert page.locator('.login-logo').evaluate('(img) => img.complete && img.naturalWidth > 0')
        assert 'Trọn trang trại,' in page.locator('h1').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        page.screenshot(path=str(OUT / f'login-{width}.png'), full_page=True)
    sign_in('owner')
    for width in [360, 390, 768, 1024, 1440]:
        page.set_viewport_size({'width': width, 'height': 1000})
        for route in ['/', '/batches/', '/operations/new/loss/?batch=1', '/reports/', '/people/new/']:
            response = page.goto(URL + route)
            page.wait_for_load_state('networkidle')
            layout = page.evaluate('''() => ({width:innerWidth, scroll:document.documentElement.scrollWidth,
                client:document.documentElement.clientWidth, text:getComputedStyle(document.body).fontSize})''')
            assert response.status == 200, (route, response.status)
            assert layout['scroll'] <= layout['client'] + 1, (route, width, layout)
            results.append({'width': width, 'route': route, 'status': response.status, **layout})
        page.goto(URL + '/')
        page.screenshot(path=str(OUT / f'dashboard-{width}.png'), full_page=True)
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(URL + '/batches/')
    page.locator('#menu-toggle').click()
    assert page.locator('#menu-toggle').get_attribute('aria-expanded') == 'true'
    page.keyboard.press('Escape')
    assert page.locator('#menu-toggle').get_attribute('aria-expanded') == 'false'
    page.locator('#record-search').fill('GA-1126')
    page.wait_for_function("new URL(location.href).searchParams.get('q') === 'GA-1126'")
    assert page.locator('tbody tr').count() == 1
    page.screenshot(path=str(OUT / 'mobile-batch-filter.png'), full_page=True)

    # A new browser-created proposal is approved, then reversed, preserving seed balances.
    sign_in('employee')
    page.goto(URL + '/operations/new/loss/?batch=1')
    page.locator('#id_quantity').fill('1')
    page.locator('#id_description').fill('Kiểm thử trình duyệt: hao hụt 1 con; sẽ đảo phiếu sau kiểm tra.')
    page.get_by_role('button', name='Gửi xác nhận', exact=True).click()
    page.wait_for_url(re.compile(r'.*/operations/\d+/(?:\?.*)?$'))
    operation_path = page.url.removeprefix(URL)
    assert page.get_by_role('button', name='Xác nhận phiếu', exact=True).count() == 0
    assert 'Cần duyệt' in page.locator('main').inner_text()
    page.screenshot(path=str(OUT / 'employee-loss-mobile.png'), full_page=True)

    sign_in('manager')
    page.goto(URL + operation_path)
    page.get_by_role('button', name='Xác nhận phiếu', exact=True).click()
    page.wait_for_load_state('networkidle')
    assert 'Đã xác nhận' in page.locator('main').inner_text()
    page.goto(URL + '/reports/')
    assert page.get_by_role('heading', name='Thu chi & chi phí sử dụng').count() == 0

    sign_in('owner')
    page.goto(URL + operation_path)
    page.locator('[name=note]').fill('Kết thúc kiểm thử trình duyệt, đảo biến động thử để giữ nguyên số liệu mẫu.')
    page.get_by_role('button', name='Yêu cầu điều chỉnh / đảo', exact=True).click()
    page.wait_for_url(re.compile(r'.*/operations/\d+/(?:\?.*)?$'))
    page.get_by_role('button', name='Xác nhận phiếu', exact=True).click()
    page.wait_for_load_state('networkidle')
    assert 'Đã xác nhận' in page.locator('main').inner_text()
    with page.expect_download() as download_info:
        page.goto(URL + '/reports/')
        page.get_by_role('link', name='Excel', exact=True).click()
    download = download_info.value
    assert download.suggested_filename.endswith('.xlsx')
    page.set_viewport_size({'width': 1440, 'height': 1000})
    page.goto(URL + '/')
    page.screenshot(path=str(OUT / 'dashboard-desktop.png'), full_page=True)
    assert not errors, errors
    browser.close()

(ROOT / 'docs' / 'browser-results.json').write_text(json.dumps({'checks': results,
    'workflow': 'employee loss → manager approval → owner reversal; Excel download; mobile menu+filter',
    'javascript_errors': errors}, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({'viewport_checks': len(results), 'workflow': 'passed', 'javascript_errors': errors}, ensure_ascii=False))
