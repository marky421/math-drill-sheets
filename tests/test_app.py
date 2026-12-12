import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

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


if __name__ == '__main__': unittest.main()
