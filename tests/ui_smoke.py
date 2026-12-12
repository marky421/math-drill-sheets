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
                segments = page.locator('.seg-group label:visible').all()
                assert len(segments) == 10
                for segment in segments:
                    box = segment.bounding_box()
                    assert box and box['height'] >= 44 and box['width'] >= 44

                page.keyboard.press('Tab')
                assert page.evaluate("""document.activeElement.matches('.banner h1 a[href="/"]')""")
                assert page.evaluate('getComputedStyle(document.activeElement).outlineStyle') != 'none'
                page.keyboard.press('Tab')
                assert page.evaluate('document.activeElement.id') == 'operation-mixed'
                page.keyboard.press('ArrowLeft')
                assert page.locator('#operation-subtraction').is_checked()
                page.keyboard.press('ArrowRight')
                assert page.locator('#operation-mixed').is_checked()
                for control in ('digits-2', 'work-some', 'count'):
                    page.keyboard.press('Tab')
                    assert page.evaluate('document.activeElement.id') == control

                page.locator('label[for="work-every"]').click()
                page.locator('label[for="digits-1"]').click()
                assert page.locator('#digits-1').is_checked()
                assert page.locator('#mixed-note').is_visible()
                assert page.locator('#work-every').is_disabled()
                assert page.locator('#work-some').is_checked()
                page.locator('label[for="operation-subtraction"]').click()
                assert page.locator('#work-warning').is_visible()
                assert page.locator('#mixed-note').is_hidden()
                assert page.locator('#work-some').is_disabled()
                assert page.locator('#work-every').is_disabled()
                assert page.locator('#work-none').is_checked()
                page.locator('label[for="operation-mixed"]').click()
                assert page.locator('#work-warning').is_hidden()
                assert page.locator('#mixed-note').is_visible()
                assert page.locator('#work-some').is_enabled()
                assert page.locator('#work-every').is_disabled()
                assert page.locator('#work-none').is_checked()
                page.locator('label[for="digits-4"]').click()
                assert page.locator('#work-every').is_enabled()
                page.locator('label[for="work-every"]').click()
                page.locator('#count').fill('100')
                assert page.locator('#count-value').inner_text() == '100'
                assert page.locator('#count').get_attribute('aria-valuetext') == '100 problems'
                page.locator('label[for="example"]').click()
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
                assert 'zoom=180' in page.locator('#preview').get_attribute('src')
                page.get_by_role('button', name='New problems, same settings').click()
                page.locator('#sheet-code').filter(has_not_text=code).wait_for()
                new_code = page.locator('#sheet-code').inner_text()
                assert new_code != code
                assert page.locator('#digits-4').is_checked()
                assert page.locator('#count').input_value() == '100'
                assert page.locator('#count-value').inner_text() == '100'
                assert page.locator('#example').is_checked()
                page.reload()
                page.locator('#result').wait_for(state='visible')
                assert page.locator('#sheet-code').inner_text() == new_code
                assert page.locator('#operation-mixed').is_checked()
                assert page.locator('#digits-4').is_checked()
                assert page.locator('#work-every').is_checked()
                assert page.locator('#count').input_value() == '100'
                assert page.locator('#count-value').inner_text() == '100'
                assert page.locator('#example').is_checked()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.set_viewport_size({'width': 320, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                browser.close()
            print('Phone workflow passed at 390 px with a layout check at 320 px')
        finally:
            server.terminate()
            server.wait(timeout=5)


if __name__ == '__main__':
    main()
