import importlib.util
import json
import os
import random
import re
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
            self.assertEqual(sheet['layout'],dict(columns=10,rows=10))
            worksheet=app.render_pdf(sheet,False)
            key=app.render_pdf(sheet,True)
            self.assertIn(b'/MediaBox [0 0 612 792]',worksheet)
            self.assertIn(b'/Count 1',worksheet)
            self.assertEqual(worksheet.count(b' re '),0)
            self.assertIn(b'(100.)',worksheet)
            self.assertIn(b'(100.)',key)
            self.assertIn(b'ABCDEFGH',worksheet)
            self.assertIn(b'ABCDEFGH',key)
            self.assertEqual(len(re.findall(rb'\([0-9]+\.\) Tj',worksheet)),100)
            self.assertEqual(len(re.findall(rb'\([0-9]+\.\) Tj',key)),100)
            # Problem-number positions and every faint guide must be identical.
            def anchors(pdf):
                return re.findall(rb'1 0 0 1 ([\d.]+) ([\d.]+) Tm \(([0-9]+)\.\) Tj',pdf)
            self.assertEqual(anchors(worksheet),anchors(key))
            self.assertEqual(worksheet.count(b'0.820 0.820 0.820 RG'),key.count(b'0.820 0.820 0.820 RG'))
            if example: self.assertIn(b'Worked example',worksheet)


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
        strikes = [line for line in pdf.splitlines() if line.startswith(b'0.200 0.200 0.200 RG')]
        self.assertEqual(strikes, [
            b'0.200 0.200 0.200 RG 0.72 w 118.48 657.40 m 124.33 667.60 l S',
            b'0.200 0.200 0.200 RG 0.72 w 111.17 657.40 m 117.02 667.60 l S',
            b'0.200 0.200 0.200 RG 0.72 w 103.86 657.40 m 109.71 667.60 l S',
        ])
        for mark in (
            b'6.60 Tf 1 0 0 1 122.89 667.60 Tm (1)',
            b'8.40 Tf 1 0 0 1 118.70 670.60 Tm (9)',
            b'8.40 Tf 1 0 0 1 111.39 670.60 Tm (6)',
            b'6.60 Tf 1 0 0 1 108.64 675.40 Tm (1)',
            b'8.40 Tf 1 0 0 1 104.09 670.60 Tm (3)',
        ):
            self.assertIn(b'0.300 0.300 0.300 rg BT /F1 ' + mark + b' Tj ET', pdf)
        self.assertEqual(app.assemble_pdf(page), pdf)


class ApiTests(unittest.TestCase):
    def test_restart_and_pdfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            env=os.environ.copy(); env['MDS_DB']=str(Path(tmp)/'sheets.db'); env['PORT']='18743'
            def start():
                p=subprocess.Popen([sys.executable,str(ROOT/'app.py')],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT)
                for _ in range(60):
                    try:
                        urllib.request.urlopen('http://127.0.0.1:18743/health',timeout=.2)
                        return p
                    except Exception: time.sleep(.05)
                p.kill(); raise AssertionError('server did not start')
            p=start()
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
                p=start()
                loaded=json.load(urllib.request.urlopen(f'http://127.0.0.1:18743/api/sheets/{code}'))
                self.assertEqual(saved,loaded)
                for kind, expected in zip(('worksheet','key'),pdfs):
                    self.assertEqual(urllib.request.urlopen(f'http://127.0.0.1:18743/api/sheets/{code}/{kind}.pdf').read(),expected)
            finally:
                p.terminate(); p.wait(timeout=5)

    def test_download_head_and_server_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            env=os.environ.copy(); env['MDS_DB']=str(Path(tmp)/'sheets.db'); env['PORT']='18744'
            p=subprocess.Popen([sys.executable,str(ROOT/'app.py')],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT)
            base='http://127.0.0.1:18744'
            try:
                for _ in range(60):
                    try:
                        urllib.request.urlopen(base+'/health',timeout=.2)
                        break
                    except Exception: time.sleep(.05)
                else: raise AssertionError('server did not start')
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


if __name__ == '__main__': unittest.main()
