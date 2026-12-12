import importlib.util
import json
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('math_drill_sheets', ROOT/'app.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)

TEXT = re.compile(r'/F[12] ([\d.]+) Tf 1 0 0 1 ([-\d.]+) ([-\d.]+) Tm \(([^()]*)\) Tj')
LINE = re.compile(r'([-\d.]+) ([-\d.]+) m ([-\d.]+) ([-\d.]+) l S')


class ColorSchemeTests(unittest.TestCase):
    css = (ROOT / 'static/style.css').read_text(encoding='utf-8')

    def root_properties(self, context):
        match = re.search(context + r'\s*:root\s*\{([^{}]*)\}', self.css)
        self.assertIsNotNone(match, context)
        return match.start(), dict(re.findall(r'--([\w-]+)\s*:\s*([^;]+);', match[1]))

    def setUp(self):
        self.dark_pos, self.dark = self.root_properties(
            r'@media\s+\(prefers-color-scheme:\s*dark\)\s*\{')
        _, self.light = self.root_properties(
            r'@media\s+[^{]*not all and \(prefers-color-scheme:\s*dark\)\s*\{')

    def test_print_restores_light_palette(self):
        print_pos, printed = self.root_properties(r'@media\s+print\b(?:\s*,[^{]+)?\s*\{')
        self.assertGreater(print_pos, self.dark_pos)
        self.assertTrue(self.dark)
        for name in self.dark:
            with self.subTest(name=name):
                self.assertEqual(printed[name], self.light[name])
        self.assertRegex(self.css, r'@media print\s*\{\s*:root\s*\{\s*color-scheme: light;')

    def test_banner_home_link_has_sun_focus_outline(self):
        html = (ROOT / 'static/index.html').read_text(encoding='utf-8')
        self.assertRegex(html, r'<header class="banner">\s*<h1>\s*<a href="/">Math Drill Sheets</a>\s*</h1>')
        self.assertRegex(self.css, r'\.banner h1 a:focus-visible\s*\{[^}]*\boutline:\s*3px solid var\(--sun\);')

    def test_text_contrast(self):
        _, common = self.root_properties(r'^')

        def luminance(palette, name):
            value = palette[name]
            if alias := re.fullmatch(r'var\(--([\w-]+)\)', value):
                return luminance(palette, alias[1])
            rgb = [int(value[i:i+2], 16) / 255 for i in (1, 3, 5)]
            linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055)**2.4 for c in rgb]
            return sum(c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

        pairs = [('ink', 'surface'), ('note', 'surface'), ('accent-ink', 'surface'),
                 ('disabled-ink', 'disabled-bg'), ('error', 'sky'), ('error', 'surface'),
                 ('banner-text', 'banner'), ('white', 'teal'), ('white', 'teal-dark'),
                 ('primary-ink', 'sun')]
        for scheme, colors in [('light', self.light), ('dark', self.dark)]:
            palette = {**common, **colors}
            for fg, bg in pairs:
                with self.subTest(scheme=scheme, fg=fg, bg=bg):
                    low, high = sorted(luminance(palette, name) for name in (fg, bg))
                    self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5)


class GeneratorTests(unittest.TestCase):
    def test_modes(self):
        for digits in range(1,5):
            for operation in ('addition','subtraction','mixed'):
                for work in ('none','some','every'):
                    raw = dict(digits=digits,operation=operation,count=30,work=work,example=False)
                    invalid = digits == 1 and ((operation == 'subtraction' and work != 'none') or (operation == 'mixed' and work == 'every'))
                    if invalid:
                        with self.assertRaises(ValueError): app.validate(raw)
                        continue
                    data = app.build(app.validate(raw))
                    problems = data['problems']
                    self.assertEqual(len(problems),30)
                    if operation == 'mixed': self.assertEqual(sum(p['op']=='+' for p in problems),15)
                    for p in problems:
                        self.assertGreaterEqual(p['a'],10**(digits-1))
                        self.assertGreaterEqual(p['b'],10**(digits-1))
                        self.assertLess(p['a'],10**digits)
                        self.assertLess(p['b'],10**digits)
                        if p['op']=='-': self.assertGreaterEqual(p['a'],p['b'])
                    worked = sum(app.needs_work(p['op'],p['a'],p['b']) for p in problems)
                    self.assertEqual(worked, {'none':0,'some':15,'every':30}[work])

    def test_dense_pdf_and_pair(self):
        for example in (False, True):
            s=app.validate(dict(digits=4,operation='mixed',count=100,work='some',example=example))
            sheet=app.build(s); sheet['code']='ABCDEFGH'
            cols, rows = app.choose_grid(100, 4, example)
            self.assertEqual(sheet['layout'],dict(columns=cols,rows=rows))
            worksheet=app.render_pdf(sheet,False)
            key=app.render_pdf(sheet,True)
            self.assertEqual(worksheet, app.render_pdf(sheet, False))
            self.assertEqual(key, app.render_pdf(sheet, True))
            self.assertIn(b'/MediaBox [0 0 612 792]',worksheet)
            self.assertIn(b'/Count 1',worksheet)
            self.assertEqual(worksheet.count(b' re '),0)
            self.assertIn(b'(100.)',worksheet)
            self.assertIn(b'(100.)',key)
            self.assertIn(b'ABCDEFGH',worksheet)
            self.assertIn(b'ABCDEFGH',key)
            self.assertEqual(len(re.findall(rb'\([0-9]+\.\) Tj',worksheet)),100)
            self.assertEqual(len(re.findall(rb'\([0-9]+\.\) Tj',key)),100)
            # Compare font size, position and text of every label, operand, sign and example mark.
            def anchors(pdf):
                return re.findall(rb'/F1 [\d.]+ Tf 1 0 0 1 [\d.]+ [\d.]+ Tm \((?:\d+\.|\d|[+-])\) Tj', pdf)
            self.assertGreaterEqual(len(anchors(worksheet)), 100 * (1+4+4+1))
            self.assertEqual(anchors(worksheet),anchors(key))
            guides = rb'0\.820 0\.820 0\.820 RG [^\n]+'
            self.assertEqual(len(re.findall(guides,worksheet)), (100 + 2*example)*5)
            self.assertEqual(re.findall(guides,worksheet), re.findall(guides,key))
            if example: self.assertIn(b'Worked example',worksheet)


class LayoutTests(unittest.TestCase):
    def test_grid_sizes(self):
        # Current minimum is 10.49 pt (four digits, 100 problems, worked example).
        for digits in range(1, 5):
            for example in (False, True):
                for count in range(10, 101, 10):
                    with self.subTest(digits=digits, example=example, count=count):
                        cols, rows = app.choose_grid(count, digits, example)
                        self.assertIn(cols*rows-count, range(cols))
                        width, height = 560/cols, (556 if example else 665)/rows
                        self.assertGreaterEqual(app.digit_size(width, height, digits), 9.0)

    def test_grid_ties(self):
        # Capped at 30 pt: among full grids, 5x2 best fits a one-digit block.
        self.assertEqual(app.choose_grid(10, 1, False), (5, 2))
        # 5x4 fits 20 exactly and is within 2% of the larger type in 7x3.
        self.assertEqual(app.choose_grid(20, 2, True), (5, 4))

    def test_saved_grid_and_partial_row(self):
        sheet = app.build(app.validate(dict(digits=4, count=10)))
        sheet['code'] = 'ABCDEFGH'
        for cols, rows in ((3, 4), (2, 5)):  # New partial grid and old saved layout
            sheet['layout'] = dict(columns=cols, rows=rows)
            page = app.Page()
            with patch.object(app, 'Page', return_value=page), patch.object(page, 'box', wraps=page.box) as box:
                app.render_pdf(sheet, False)
            self.assertEqual(box.call_count, 10)
            x, bottom, width, height, _ = box.call_args.args
            self.assertAlmostEqual(width, 560/cols)
            self.assertAlmostEqual(height, 665/rows)
            self.assertAlmostEqual(x, 26 + (9 % cols)*width)
            self.assertAlmostEqual(bottom, 34)

    def check_geometry(self, a, b, op, digits, width, height, example=False):
        page = app.Page()
        x, top = 26, 682
        app.draw_problem(page, x, top, width, height, dict(a=a,b=b,op=op), digits,
                         key=True, example=example, number=100)
        for part in page.parts:
            text = TEXT.search(part)
            if text:
                points = [tuple(map(float, text.group(2, 3)))]
            else:
                line = LINE.search(part)
                self.assertIsNotNone(line, part)
                x1, y1, x2, y2 = map(float, line.groups())
                points = [(x1, y1), (x2, y2)]
            for px, py in points:
                self.assertTrue(x <= px <= x + width and top-height <= py <= top, part)
        return page

    def test_problem_geometry(self):
        for digits in range(1, 5):
            nines = 10**digits - 1
            for count in (10, 30, 60, 100):
                for example in (False, True):
                    with self.subTest(digits=digits, count=count, example=example):
                        cols, rows = app.choose_grid(count, digits, example)
                        w, h = 560/cols, (556 if example else 665)/rows
                        page = self.check_geometry(nines, nines, '+', digits, w, h)
                        answers = [TEXT.search(p) for p in page.parts if '/F2 ' in p]
                        self.assertEqual(''.join(m[4] for m in sorted(answers, key=lambda m: float(m[2]))),
                                         str(nines+nines))
                        xs = sorted(float(m[2]) for m in answers)
                        size = float(answers[0][1])
                        self.assertAlmostEqual(size, min(w/((digits+1)*.85+.5), h/5.3, 30), delta=.01)
                        for left, right in zip(xs, xs[1:]):
                            self.assertAlmostEqual(right-left, .85*size, delta=.02)
                        self.assertAlmostEqual((xs[0]+xs[-1]+.556*size)/2, 26+w/2, delta=.02)

    def test_example_geometry(self):
        for a, b, op in ((4703,1808,'-'), (1000,1,'-'), (28,17,'+'), (999,1,'+')):
            with self.subTest(a=a, b=b):
                digits = len(str(a))
                page = self.check_geometry(a, b, op, digits, 112, 84, example=True)
                if op == '+':
                    marks = [TEXT.search(p) for p in page.parts if p.startswith('0.300 0.300 0.300 rg')]
                    places = [1] if a == 28 else [1,2,3]
                    self.assertEqual(len(marks), len(places))
                    size = 84/5.3
                    for mark, place in zip(marks, places):
                        self.assertEqual(mark[4], '1')
                        self.assertAlmostEqual(float(mark[1]), .6*size, delta=.01)
                        center = float(mark[2]) + .556*float(mark[1])/2
                        self.assertAlmostEqual(center, 82 + (digits/2-place)*.85*size, delta=.02)
                        self.assertTrue(682-1.4*size-.01 <= float(mark[3]) <= 682-.45*size-.72*float(mark[1]))

    def test_two_digit_fill(self):
        cols, rows = app.choose_grid(30, 2, False)
        height = 665/rows
        page = self.check_geometry(99, 99, '+', 2, 560/cols, height)
        digits = [m for m in TEXT.finditer('\n'.join(page.parts)) if m[4].isdigit()]
        top = max(float(m[3]) + .72*float(m[1]) for m in digits)  # Helvetica digit ink height
        bottom = min(float(m[3]) for m in digits)
        self.assertGreaterEqual((top-bottom)/height, .55)


class WorkedExampleTests(unittest.TestCase):
    def test_carry_marks(self):
        for a, b, expected in (
            (28, 17, [(1, '1')]),
            (99, 1, [(1, '1'), (2, '1')]),
            (999, 1, [(1, '1'), (2, '1'), (3, '1')]),
            (23, 14, []),
        ):
            with self.subTest(a=a, b=b):
                self.assertEqual(app.carry_marks(a, b), expected)

    def test_borrow_marks(self):
        # Each mark is (place, reduced digit or None, receives a leading 1).
        for a, b, expected in (
            (47, 18, [(0, None, True), (1, 3, False)]),
            (52, 27, [(0, None, True), (1, 4, False)]),
            (4703, 1808, [(0, None, True), (1, 9, False), (2, 6, True), (3, 3, False)]),
            (1000, 1, [(0, None, True), (1, 9, False), (2, 9, False), (3, 0, False)]),
            (3000, 1111, [(0, None, True), (1, 9, False), (2, 9, False), (3, 2, False)]),
            (100, 1, [(0, None, True), (1, 9, False), (2, 0, False)]),
            (47, 12, []),
        ):
            with self.subTest(a=a, b=b):
                self.assertEqual(app.borrow_marks(a, b), expected)

    def test_borrow_marks_reproduce_column_subtraction(self):
        def check(a, b):
            with self.subTest(a=a, b=b):
                marks = {place: (reduced, receives) for place, reduced, receives in app.borrow_marks(a, b)}
                result = 0
                for place in range(len(str(a))):
                    power = 10**place
                    reduced, receives = marks.get(place, (None, False))
                    digit = a // power % 10 if reduced is None else reduced
                    difference = digit + 10 * receives - b // power % 10
                    self.assertIn(difference, range(10))
                    result += difference * power
                self.assertEqual(result, a - b)

        for a in range(10, 100):
            for b in range(a + 1):
                check(a, b)
        rng = random.Random(42)
        for digits in (3, 4):
            for _ in range(300):
                a = rng.randrange(10**(digits-1), 10**digits)
                check(a, rng.randrange(a + 1))

    def test_subtraction_example_pdf(self):
        settings = app.validate(dict(operation='subtraction', digits=4, count=10, work='every', example=True))
        sheet = app.build(settings)
        sheet['code'] = 'ABCDEFGH'
        page = app.Page()
        with patch.object(app, 'Page', return_value=page):
            pdf = app.render_pdf(sheet, key=False)

        self.assertEqual(pdf.count(b'/Type /Page '), 1)
        self.assertIn(b'/Count 1', pdf)
        # 4703 - 1808 has adjacent strikes and both types of receive mark.
        strikes = [LINE.search(p) for p in page.parts if p.startswith('0.200 0.200 0.200 RG')]
        marks = [TEXT.search(p) for p in page.parts if p.startswith('0.300 0.300 0.300 rg BT /F1')]
        size, pitch = 84/5.3, .85*84/5.3
        ones = 26 + 112/2 + 2*pitch
        upper = 682 - 2.55*size
        self.assertEqual(len(strikes), 3)
        for strike, place in zip(strikes, (1, 2, 3)):
            x1, y1, x2, y2 = map(float, strike.groups())
            gx = ones - place*pitch
            self.assertTrue(gx-pitch/2 < x1 < gx < x2 < gx+pitch/2)
            self.assertTrue(y1 < upper < upper+.7*size < y2)
        expected = [(0, '1', .52), (1, '9', .67), (2, '6', .67), (2, '1', .52), (3, '3', .67)]
        self.assertEqual(len(marks), len(expected))
        for mark, (place, digit, fraction) in zip(marks, expected):
            font_size, x, y = map(float, mark.group(1, 2, 3))
            gx = ones - place*pitch
            self.assertEqual(mark[4], digit)
            self.assertAlmostEqual(font_size, fraction*size, delta=.01)
            self.assertTrue(gx-pitch/2 <= x < x+.556*font_size <= gx+pitch/2)
            self.assertTrue(682-1.4*size-.01 <= y < y+.72*font_size < 682-.45*size)
        leading, reduced = marks[3], marks[2]
        self.assertLess(float(leading[2])+.556*float(leading[1]), float(reduced[2]))
        self.assertEqual(app.assemble_pdf(page), pdf)


def start_server(tmp, port):
    env = dict(os.environ, MDS_DB=str(Path(tmp) / 'sheets.db'), PORT=str(port))
    process = subprocess.Popen(
        [sys.executable, str(ROOT / 'app.py')], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )
    health_url = f'http://127.0.0.1:{port}/health'
    deadline = time.monotonic() + 15
    try:
        while True:
            exit_code = process.poll()
            if exit_code is not None:
                raise AssertionError(f'Server on port {port} exited before startup (exit code {exit_code})')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(f'Server on port {port} did not respond to /health within 15 seconds')
            try:
                with urllib.request.urlopen(health_url, timeout=min(.2, remaining)) as response:
                    if response.status == 200 and process.poll() is None:
                        return process
            except (OSError, urllib.error.URLError):
                pass
            time.sleep(min(.05, max(0, deadline - time.monotonic())))
    except BaseException:
        process.kill()
        process.wait()
        raise


class ApiTests(unittest.TestCase):
    def test_restart_and_pdfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = start_server(tmp, 18743)
            try:
                body=json.dumps(dict(digits=2,operation='mixed',count=30,work='some',example=True)).encode()
                req=urllib.request.Request('http://127.0.0.1:18743/api/sheets',body,{'Content-Type':'application/json'})
                saved=json.load(urllib.request.urlopen(req))
                code=saved['code']
                self.assertRegex(code,r'^[A-Z2-9]{8}$')
                pdfs=[]
                for kind in ('worksheet','key'):
                    response=urllib.request.urlopen(f'http://127.0.0.1:18743/api/sheets/{code}/{kind}.pdf')
                    self.assertEqual(response.headers.get_content_type(),'application/pdf')
                    pdfs.append(response.read())
                self.assertNotEqual(*pdfs)
                p.terminate(); p.wait(timeout=5)
                p = start_server(tmp, 18743)
                loaded=json.load(urllib.request.urlopen(f'http://127.0.0.1:18743/api/sheets/{code}'))
                self.assertEqual(saved,loaded)
                for kind, expected in zip(('worksheet','key'),pdfs):
                    self.assertEqual(urllib.request.urlopen(f'http://127.0.0.1:18743/api/sheets/{code}/{kind}.pdf').read(),expected)
            finally:
                p.terminate(); p.wait(timeout=5)

    def test_download_head_and_server_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = 'http://127.0.0.1:18744'
            p = start_server(tmp, 18744)
            try:
                req=urllib.request.Request(base+'/api/sheets',json.dumps(dict(digits=2,operation='mixed',count=10,work='some')).encode(),{'Content-Type':'application/json'})
                saved=json.load(urllib.request.urlopen(req)); code=saved['code']
                for kind, label in (('worksheet','worksheet'),('key','answer-key')):
                    path=f'/api/sheets/{code}/{kind}.pdf'
                    inline=urllib.request.urlopen(base+path)
                    inline_body=inline.read()
                    self.assertTrue(inline.headers['Content-Disposition'].startswith('inline'))
                    downloaded=urllib.request.urlopen(base+path+'?download=1')
                    self.assertTrue(downloaded.headers['Content-Disposition'].startswith('attachment'))
                    self.assertIn(code,downloaded.headers['Content-Disposition'])
                    self.assertIn(label,downloaded.headers['Content-Disposition'])
                    self.assertEqual(downloaded.read(),inline_body)
                    response=urllib.request.urlopen(urllib.request.Request(base+path,method='HEAD'))
                    self.assertEqual(response.status,200)
                    self.assertEqual(int(response.headers['Content-Length']),len(inline_body))
                    self.assertEqual(response.read(),b'')
                    self.assertEqual(response.headers['Server'],'math-drill-sheets')
                for path in ('/health','/'):
                    get=urllib.request.urlopen(base+path); body=get.read()
                    head=urllib.request.urlopen(urllib.request.Request(base+path,method='HEAD'))
                    self.assertEqual(head.status,200)
                    self.assertEqual(int(head.headers['Content-Length']),len(body))
                    self.assertEqual(head.read(),b'')
                with self.assertRaises(urllib.error.HTTPError) as missing:
                    urllib.request.urlopen(urllib.request.Request(base+'/missing',method='HEAD'))
                self.assertEqual(missing.exception.code,404)
                self.assertEqual(urllib.request.urlopen(base+'/health').headers['Server'],'math-drill-sheets')
            finally:
                p.terminate(); p.wait(timeout=5)

    def test_icon_routes(self):
        icons = (
            ('favicon.svg', 'image/svg+xml', None),
            ('favicon-32.png', 'image/png', (32, 32)),
            ('apple-touch-icon.png', 'image/png', (180, 180)),
        )
        base = 'http://127.0.0.1:18746'
        with tempfile.TemporaryDirectory() as tmp:
            process = start_server(tmp, 18746)
            try:
                for name, content_type, size in icons:
                    with self.subTest(icon=name):
                        url = f'{base}/{name}'
                        with urllib.request.urlopen(url) as response:
                            self.assertEqual(response.status, 200)
                            self.assertEqual(response.headers['Content-Type'], content_type)
                            body = response.read()
                        self.assertEqual(body, (ROOT / 'static' / name).read_bytes())
                        if size is not None:
                            self.assertTrue(body.startswith(b'\x89PNG\r\n\x1a\n'))
                            chunk_type, width, height = struct.unpack_from('>4sII', body, 12)
                            self.assertEqual(chunk_type, b'IHDR')
                            self.assertEqual((width, height), size)
                        request = urllib.request.Request(url, method='HEAD')
                        with urllib.request.urlopen(request) as response:
                            self.assertEqual(response.status, 200)
                            self.assertEqual(response.headers['Content-Length'], str(len(body)))
                            self.assertEqual(response.read(), b'')

                with urllib.request.urlopen(base + '/') as response:
                    html = response.read().decode('utf-8')
                self.assertIn('<link rel="icon" href="/favicon.svg" type="image/svg+xml">', html)
                self.assertIn('<link rel="icon" href="/favicon-32.png" sizes="32x32" type="image/png">', html)
                self.assertIn('<link rel="apple-touch-icon" href="/apple-touch-icon.png">', html)
            finally:
                process.terminate()
                process.wait(timeout=5)


if __name__ == '__main__': unittest.main()
