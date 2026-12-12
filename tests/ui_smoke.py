"""Run in CI with Playwright's Chromium to check the phone workflow."""
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env['MDS_DB'] = str(Path(tmp) / 'sheets.db')
        env['PORT'] = '18745'
        server = subprocess.Popen([sys.executable, str(ROOT / 'app.py')], cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        try:
            for _ in range(60):
                try:
                    urllib.request.urlopen('http://127.0.0.1:18745/health', timeout=.5)
                    break
                except Exception:
                    time.sleep(.1)
            else:
                raise AssertionError('Server did not start')
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width':390,'height':844}, device_scale_factor=1)
                page.goto('http://127.0.0.1:18745/')
                assert page.title() == 'Math Drill Sheets'
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.locator('#digits').select_option('1')
                page.locator('#operation').select_option('subtraction')
                assert page.locator('#work-warning').is_visible()
                assert page.locator('#work option[value="some"]').is_disabled()
                assert page.locator('#work option[value="every"]').is_disabled()
                page.locator('#operation').select_option('mixed')
                assert page.locator('#work-warning').is_hidden()
                assert page.locator('#mixed-note').is_visible()
                assert page.locator('#work option[value="every"]').is_disabled()
                page.locator('#digits').select_option('4')
                page.locator('#count').select_option('100')
                page.locator('#example').check()
                page.get_by_role('button', name='Generate worksheet').click()
                page.locator('#result').wait_for(state='visible')
                code = page.locator('#sheet-code').inner_text()
                assert re.fullmatch(r'[A-Z2-9]{8}', code)
                assert page.locator('#worksheet-link').get_attribute('href') == f'/api/sheets/{code}/worksheet.pdf'
                assert page.locator('#key-link').get_attribute('href') == f'/api/sheets/{code}/key.pdf'
                assert page.locator('#download-worksheet-link').get_attribute('href') == f'/api/sheets/{code}/worksheet.pdf?download=1'
                assert page.locator('#download-key-link').get_attribute('href') == f'/api/sheets/{code}/key.pdf?download=1'
                with page.expect_popup() as worksheet_popup:
                    page.locator('#worksheet-link').click()
                assert worksheet_popup.value
                with page.expect_popup() as key_popup:
                    page.locator('#key-link').click()
                assert key_popup.value
                for kind in ('worksheet', 'key'):
                    response = page.request.get(f'http://127.0.0.1:18745/api/sheets/{code}/{kind}.pdf')
                    assert response.ok and response.headers['content-type'] == 'application/pdf'
                    assert response.body().startswith(b'%PDF-1.4')
                page.get_by_role('tab', name='Answer key').click()
                assert '/key.pdf' in page.locator('#preview').get_attribute('src')
                page.locator('#zoom').press('End')
                assert page.locator('#zoom-value').inner_text() == '180%'
                page.get_by_role('button', name='New problems, same settings').click()
                page.locator('#sheet-code').filter(has_not_text=code).wait_for()
                new_code = page.locator('#sheet-code').inner_text()
                assert new_code != code
                assert page.locator('#digits').input_value() == '4'
                assert page.locator('#count').input_value() == '100'
                page.reload()
                page.locator('#result').wait_for(state='visible')
                assert page.locator('#sheet-code').inner_text() == new_code
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                browser.close()
            print('Phone workflow passed at 390 px')
        finally:
            server.terminate()
            server.wait(timeout=5)


if __name__ == '__main__':
    main()
