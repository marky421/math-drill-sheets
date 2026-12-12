#!/usr/bin/env python3
"""Math Drill Sheets: one process, one SQLite file, no third-party packages."""
import json
import os
import random
import re
import secrets
import sqlite3
import string
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get('MDS_DB', '/data/sheets.db'))
ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=15)
    db.execute('CREATE TABLE IF NOT EXISTS sheets (code TEXT PRIMARY KEY, created TEXT NOT NULL, data TEXT NOT NULL)')
    return db


def needs_work(op, a, b):
    if op == '+':
        carry = 0
        while a or b:
            carry = (a % 10 + b % 10 + carry) // 10
            if carry:
                return True
            a //= 10
            b //= 10
        return False
    borrow = 0
    while a or b:
        if a % 10 - borrow < b % 10:
            return True
        a //= 10
        b //= 10
    return False


def validate(raw):
    if not isinstance(raw, dict):
        raise ValueError('Settings must be an object.')
    op = raw.get('operation', 'mixed')
    digits = raw.get('digits', 2)
    count = raw.get('count', 30)
    work = raw.get('work', 'some')
    example = raw.get('example', False)
    if op not in ('addition', 'subtraction', 'mixed'):
        raise ValueError('Choose addition, subtraction, or mixed.')
    if type(digits) is not int or digits not in (1, 2, 3, 4):
        raise ValueError('Digit count must be 1–4.')
    if type(count) is not int or count not in range(10, 101, 10):
        raise ValueError('Problem count must be 10–100 in steps of 10.')
    if work not in ('none', 'some', 'every'):
        raise ValueError('Choose None, Some, or Every problem.')
    if type(example) is not bool:
        raise ValueError('Example must be on or off.')
    if digits == 1 and op == 'subtraction' and work != 'none':
        raise ValueError('One-digit subtraction cannot borrow. Choose None.')
    if digits == 1 and op == 'mixed' and work == 'every':
        raise ValueError('One-digit mixed cannot make every problem carry or borrow. Choose None or Some.')
    return dict(operation=op, digits=digits, count=count, work=work, example=example)


def make_problem(op, digits, want_work, rng):
    low = 1 if digits == 1 else 10 ** (digits - 1)
    high = 10 ** digits - 1
    if not want_work and op == '+':
        while True:
            aa, bb = [], []
            for pos in range(digits):
                a_min = 1 if pos == digits - 1 else 0
                a = rng.randint(a_min, 9)
                b_min = 1 if pos == digits - 1 else 0
                if a + b_min > 9:
                    break
                b = rng.randint(b_min, 9 - a)
                aa.append(str(a)); bb.append(str(b))
            if len(aa) == digits:
                return dict(op=op, a=int(''.join(reversed(aa))), b=int(''.join(reversed(bb))))
    if not want_work and op == '-':
        aa, bb = [], []
        for pos in range(digits):
            minimum = 1 if pos == digits - 1 else 0
            a = rng.randint(minimum, 9)
            b = rng.randint(minimum, a)
            aa.append(str(a)); bb.append(str(b))
        return dict(op=op, a=int(''.join(reversed(aa))), b=int(''.join(reversed(bb))))
    for _ in range(10000):
        a, b = rng.randint(low, high), rng.randint(low, high)
        if op == '-' and a < b:
            a, b = b, a
        if needs_work(op, a, b) == want_work:
            return dict(op=op, a=a, b=b)
    raise RuntimeError('Could not generate a matching problem.')


def grid_columns(count):
    if count <= 10: return 2
    if count <= 20: return 4
    if count <= 50: return 5
    return (count + 9) // 10


def build(settings):
    rng = random.SystemRandom()
    n = settings['count']
    if settings['operation'] == 'mixed':
        ops = ['+'] * (n // 2) + ['-'] * (n // 2)
    else:
        ops = [('+' if settings['operation'] == 'addition' else '-')] * n
    rng.shuffle(ops)
    flags = [False] * n
    if settings['work'] == 'every':
        flags = [True] * n
    elif settings['work'] == 'some':
        if settings['digits'] == 1 and settings['operation'] == 'mixed':
            flags = [op == '+' for op in ops]
        else:
            for op in ('+', '-'):
                indices = [i for i, current in enumerate(ops) if current == op]
                rng.shuffle(indices)
                for i in indices[:len(indices) // 2]:
                    flags[i] = True
            # With counts of 10, 30, etc., each operation has an odd share.
            short = n // 2 - sum(flags)
            if short:
                choices = [i for i, flag in enumerate(flags) if not flag]
                rng.shuffle(choices)
                for i in choices[:short]: flags[i] = True
    problems = [make_problem(op, settings['digits'], flags[i], rng) for i, op in enumerate(ops)]
    columns = grid_columns(n)
    return dict(settings=settings, problems=problems, layout=dict(columns=columns, rows=(n + columns - 1) // columns))


def save(data):
    with connect() as db:
        for _ in range(20):
            code = ''.join(secrets.choice(ALPHABET) for _ in range(8))
            try:
                data['code'] = code
                db.execute('INSERT INTO sheets VALUES (?, ?, ?)', (code, datetime.now(timezone.utc).isoformat(), json.dumps(data, separators=(',', ':'))))
                return data
            except sqlite3.IntegrityError:
                pass
    raise RuntimeError('Could not reserve a sheet code.')


def load(code):
    with connect() as db:
        row = db.execute('SELECT data FROM sheets WHERE code=?', (code,)).fetchone()
    return json.loads(row[0]) if row else None


def pdf_escape(value):
    return str(value).replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


class Page:
    def __init__(self): self.parts = []
    def text(self, x, y, s, size=10, color=(0, 0, 0), font='F1'):
        r, g, b = color
        self.parts.append(f'{r:.3f} {g:.3f} {b:.3f} rg BT /{font} {size:.2f} Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({pdf_escape(s)}) Tj ET')
    def line(self, x1, y1, x2, y2, color=(0, 0, 0), width=.5):
        r, g, b = color
        self.parts.append(f'{r:.3f} {g:.3f} {b:.3f} RG {width:.2f} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S')
    def box(self, x, y, w, h, color=(.8, .8, .8)):
        self.line(x,y,x+w,y,color); self.line(x+w,y,x+w,y+h,color)
        self.line(x+w,y+h,x,y+h,color); self.line(x,y+h,x,y,color)


def carry_marks(a, b):
    """Return carry marks indexed from the ones column."""
    marks = []
    carry = 0
    for i in range(max(len(str(a)), len(str(b)))):
        da, db = (a // 10**i) % 10, (b // 10**i) % 10
        carry = (da + db + carry) // 10
        if carry: marks.append((i + 1, '1'))
    return marks


def borrow_marks(a, b):
    """Return (place, reduced digit or None, receives a leading 1) for marked columns."""
    marks = []
    lent = False
    for place in range(len(str(a))):
        digit = a % 10 - lent
        borrow = digit < b % 10
        # A zero that passes a borrow to the right is rewritten as 9.
        reduced = digit % 10 if lent else None
        receives = borrow and digit >= 0
        if lent or receives:
            marks.append((place, reduced, receives))
        lent = borrow
        a //= 10
        b //= 10
    return marks


def draw_problem(page, x, top, width, height, problem, digits, key=False, example=False, number=None, max_scale=1):
    # All coordinates are computed solely from the saved grid and settings.
    scale = min(max_scale, width / 68, height / 60)
    size = 10.5 * scale
    step = 10.5 * scale
    number_size = 7 * scale
    right = x + width - 5 * scale
    upper = top - 20 * scale
    lower = upper - 13 * scale
    base = lower - 4 * scale
    answer_y = base - 14 * scale
    if number is not None:
        page.text(x + 3, top - 9 * scale, f'{number}.', number_size, (.35,.35,.35))
    a, b, op = problem['a'], problem['b'], problem['op']
    page.text(right - len(str(a))*step*.58, upper, a, size)
    page.text(right - len(str(b))*step*.58, lower, b, size)
    page.text(right - (digits+1)*step*.58, lower, op, size)
    page.line(right - (digits+1)*step*.63, base, right + 1, base, (.12,.12,.12), .7)
    # Faint place-value guides also mark the student's answer area.
    for i in range(digits + 1):
        gx = right - i*step*.58
        page.line(gx-1, answer_y-3, gx+5, answer_y-3, (.82,.82,.82), .35)
    if key or example:
        result = a+b if op == '+' else a-b
        page.text(right - len(str(result))*step*.58, answer_y, result, size, (.05,.19,.44), 'F2')
    if example and op == '+':
        for place, mark in carry_marks(a, b):
            if place <= digits:
                gx = right - (place+1)*step*.58
                page.text(gx, upper + 8*scale, mark, 6*scale, (.30,.30,.30))
    elif example:
        gray = (.30,.30,.30)
        cw = step*.58
        for place, reduced, receives in borrow_marks(a, b):
            gx = right - (place+1)*cw
            if reduced is not None:
                page.line(gx + .15*cw, upper - .5*scale, gx + .95*cw, upper + 8*scale,
                          (.20,.20,.20), .6*scale)
                reduced_size = 7*scale
                page.text(gx + (cw - .556*reduced_size)/2, upper + 10.5*scale,
                          reduced, reduced_size, gray)
            if receives:
                dx, dy = (-1.2, 14.5) if reduced is not None else (-1.5, 8)
                page.text(gx + dx*scale, upper + dy*scale, '1', 5.5*scale, gray)


def render_pdf(sheet, key):
    settings = sheet['settings']; problems = sheet['problems']; layout = sheet['layout']
    page = Page(); margin = 26; usable = 612 - 2*margin
    title = 'ANSWER KEY' if key else 'MATH WORKSHEET'
    page.text(margin, 760, title, 17, font='F2')
    page.text(494, 764, sheet['code'], 8, (.3,.3,.3), 'F2')
    page.text(margin, 737, 'Name:', 10); page.line(61,734,239,734, (.5,.5,.5))
    page.text(262,737,'Date:',10); page.line(292,734,413,734, (.5,.5,.5))
    page.text(434,737,f'Score: ____ / {settings["count"]}',9)
    page.text(margin,716,'Time: ____ min ____ sec',9)
    label = {'addition':'Addition','subtraction':'Subtraction','mixed':'Mixed'}[settings['operation']]
    page.text(412,716,f'{label}  |  {settings["digits"]} digit',8, (.35,.35,.35))
    page.line(margin,705,612-margin,705,(.7,.7,.7),.5)
    grid_top = 699
    if settings['example']:
        page.text(margin,690,'Worked example (not scored)',8, (.35,.35,.35),'F2')
        if settings['operation'] == 'mixed':
            examples = [('+', 28, 17), ('-', 47, 18)] if settings['work'] != 'none' else [('+', 23, 14), ('-', 47, 12)]
        elif settings['operation'] == 'addition':
            examples = [('+', 28, 17) if settings['work'] != 'none' else ('+', 23, 14)]
        else:
            examples = [('-', 47, 18) if settings['work'] != 'none' else ('-', 47, 12)]
        example_top, example_height = 682, 72
        # Scale examples to the selected digit length while preserving their method.
        for i, (op,a,b) in enumerate(examples):
            d = settings['digits']
            if d == 1:
                a,b = (7,5) if op == '+' and settings['work'] != 'none' else ((4,3) if op == '+' else (7,2))
            elif d > 2:
                factor=10**(d-2)
                a=a*factor+3
                b=b*factor+(8 if settings['work'] != 'none' else 2)
            x = margin + i*124
            draw_problem(page, x, example_top, 112, example_height, dict(op=op,a=a,b=b), d,
                         key=True, example=True, max_scale=1.2)
        separator_y = example_top - example_height - 3
        page.line(margin,separator_y,612-margin,separator_y,(.85,.85,.85),.4)
        grid_top = separator_y - 5
    cols, rows = layout['columns'], layout['rows']
    cell_w, cell_h = usable/cols, (grid_top-34)/rows
    for i, problem in enumerate(problems):
        col, row = i % cols, i // cols
        x, top = margin + col*cell_w, grid_top-row*cell_h
        page.box(x, top-cell_h, cell_w, cell_h, (.88,.88,.88))
        draw_problem(page,x,top,cell_w,cell_h,problem,settings['digits'],key=key,number=i+1)
    page.text(margin,20,f'{sheet["code"]}  |  {"Answer key" if key else "Worksheet"}',7,(.45,.45,.45))
    return assemble_pdf(page)


def assemble_pdf(page):
    stream = ('\n'.join(page.parts)+'\n').encode('ascii')
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>',
        b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'endstream'
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out)); out += f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n'
    start = len(out)
    out += f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode()
    for offset in offsets[1:]: out += f'{offset:010d} 00000 n \n'.encode()
    out += f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode()
    return bytes(out)


class Handler(BaseHTTPRequestHandler):
    def version_string(self): return 'math-drill-sheets'
    def respond(self, status, body, content_type, disposition=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        if disposition: self.send_header('Content-Disposition', disposition)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)
    def json(self,status,data): self.respond(status,json.dumps(data).encode(),'application/json; charset=utf-8')
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ('/', '/app.js', '/style.css'):
            name = 'index.html' if path == '/' else path[1:]
            kind = {'index.html':'text/html','app.js':'text/javascript','style.css':'text/css'}[name]
            self.respond(200,(ROOT/'static'/name).read_bytes(),kind+'; charset=utf-8'); return
        if path == '/health': self.json(200,{'ok':True}); return
        match = re.fullmatch(r'/api/sheets/([A-Z2-9]{8})(?:/(worksheet|key)\.pdf)?', path)
        if match:
            code, kind = match.groups(); data = load(code)
            if data is None: self.json(404,{'error':'Sheet code not found.'}); return
            if kind:
                body = render_pdf(data, kind == 'key')
                download = parse_qs(urlparse(self.path).query).get('download') == ['1']
                filename = f'math-drill-{code}-{"answer-key" if kind == "key" else "worksheet"}.pdf'
                self.respond(200,body,'application/pdf',f'{"attachment" if download else "inline"}; filename="{filename}"')
            else: self.json(200,data)
            return
        self.json(404,{'error':'Not found.'})
    do_HEAD = do_GET
    def do_POST(self):
        if urlparse(self.path).path != '/api/sheets': self.json(404,{'error':'Not found.'}); return
        try:
            length = int(self.headers.get('Content-Length','0'))
            if length < 1 or length > 4096: raise ValueError('Invalid request size.')
            settings = validate(json.loads(self.rfile.read(length)))
            data = save(build(settings))
            self.json(201,data)
        except (ValueError, json.JSONDecodeError) as exc:
            self.json(400,{'error':str(exc)})
    def log_message(self, format, *args):
        print('%s %s' % (self.address_string(), format % args), flush=True)


if __name__ == '__main__':
    with connect(): pass
    server = ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT','8000'))), Handler)
    print(f'Math Drill Sheets listening on {server.server_address[1]}',flush=True)
    server.serve_forever()
