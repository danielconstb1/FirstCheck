"""Alarm summary and ladder drawing as a vector PDF. Pure Python, offline; writes only the file the user chose."""
import math, re, zlib
import product
from ladder_view import draw_ladder

PAGE_W, PAGE_H, MARGIN, HEAD = 842, 595, 36, 26        # A4 landscape, points
PX = 4 / 3                                             # canvas pixels per font point
FONTS = {'F1': 'Helvetica', 'F2': 'Helvetica-Bold', 'F3': 'Courier', 'F4': 'Courier-Bold'}
REPLACE = str.maketrans({'≈': '~', '✎': '*', '→': '>', '\ufffd': '?', '≤': '<', '≥': '>'})
MAX_SCALE, MIN_SCALE, OVERLAP = .75, .45, 60
_metrics = {}

def _width(text, font, size):
    if not _metrics:
        import schematic_import; schematic_import.load_pypdf()
        from pypdf._codecs.core_font_metrics import CORE_FONT_METRICS
        for k, n in FONTS.items(): _metrics[k] = CORE_FONT_METRICS[n].character_widths
    w = _metrics[font]; return sum(w.get(c, w['default']) for c in text) * size / 1000

def _wrap(text, font, size, width):
    out = []
    for para in text.split('\n'):
        line = ''
        for word in re.findall(r'\s*\S+|\s+$', para) or ['']:
            if line and _width(line + word, font, size) > width: out.append(line); line = '    ' + word.lstrip() if para.startswith('  ') else word.lstrip()
            else: line += word
            while _width(line, font, size) > width and len(line) > 1:
                k = len(line)
                while k > 1 and _width(line[:k], font, size) > width: k -= 1
                out.append(line[:k]); line = line[k:]
        out.append(line)
    return out

def _rgb(color): return ' '.join(f'{int(color[i:i + 2], 16) / 255:.3f}' for i in (1, 3, 5))
def _string(text): return '(' + re.sub(r'([\\()])', r'\\\1', text.translate(REPLACE).encode('cp1252', 'replace').decode('latin-1')) + ')'

class Recorder:
    """The canvas calls used by draw_ladder, kept as a list."""
    def __init__(self): self.ops = []; self.size = (0, 0)
    def create_line(self, *c, fill='#000000', width=1): self.ops.append(('line', c, fill, width))
    def create_rectangle(self, *c, outline='#000000', width=1, fill='#ffffff'): self.ops.append(('rect', c, outline, width, fill))
    def create_arc(self, *c, start=0, extent=90, style='arc', outline='#000000', width=1): self.ops.append(('arc', c, start, extent, outline, width))
    def create_text(self, x, y, text='', fill='#000000', font=('', 10), anchor='center', width=0, justify='left'):
        if text: self.ops.append(('text', x, y, text, fill, font, anchor, width, justify))
    def configure(self, scrollregion=None, **_):
        if scrollregion: self.size = scrollregion[2:]
    def delete(self, *_): pass
    xview_moveto = yview_moveto = delete

class _Pdf:
    def __init__(self, title): self.pages = []; self.title = title
    def page(self):
        self.pages.append([]); self.text(MARGIN, PAGE_H - MARGIN + 4, self.title, 'F2', 10)
    def add(self, s): self.pages[-1].append(s)
    def text(self, x, y, s, font, size, color='#20252b'): self.add(f'BT {_rgb(color)} rg /{font} {size:.2f} Tf {x:.2f} {y:.2f} Td {_string(s)} Tj ET')
    def data(self):
        n = len(self.pages); objects = []
        objects.append('<< /Type /Catalog /Pages 2 0 R >>')
        objects.append(f"<< /Type /Pages /Count {n} /Kids [{' '.join(f'{7 + 2 * i} 0 R' for i in range(n))}] >>")
        objects += [f'<< /Type /Font /Subtype /Type1 /BaseFont /{b} /Encoding /WinAnsiEncoding >>' for b in FONTS.values()]
        fonts = ' '.join(f'/{k} {3 + i} 0 R' for i, k in enumerate(FONTS)); blobs = [o.encode('latin-1') for o in objects]
        for i, page in enumerate(self.pages):
            foot = f'BT 0.33 0.38 0.44 rg /F1 8 Tf {MARGIN} 20 Td {_string(product.NAME + " | OFFLINE: static program evidence, no live values | page " + str(i + 1) + " of " + str(n))} Tj ET'
            body = zlib.compress('\n'.join(page + [foot]).encode('latin-1'))
            blobs.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Resources << /Font << {fonts} >> >> /Contents {8 + 2 * i} 0 R >>'.encode())
            blobs.append(f'<< /Length {len(body)} /Filter /FlateDecode >>\nstream\n'.encode() + body + b'\nendstream')
        out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n'); at = []
        for i, b in enumerate(blobs, 1): at.append(len(out)); out += f'{i} 0 obj\n'.encode() + b + b'\nendobj\n'
        start = len(out); out += f'xref\n0 {len(blobs) + 1}\n0000000000 65535 f \n'.encode() + b''.join(f'{a:010d} 00000 n \n'.encode() for a in at)
        return bytes(out + f'trailer\n<< /Size {len(blobs) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())

def _draw(pdf, ops, x0, y0, s):
    left, top = MARGIN, PAGE_H - MARGIN - HEAD
    def pt(x, y): return left + (x - x0) * s, top - (y - y0) * s
    for op in ops:
        if op[0] == 'line':
            p = [pt(*op[1][i:i + 2]) for i in range(0, len(op[1]), 2)]
            pdf.add(f'{_rgb(op[2])} RG {op[3] * s:.2f} w ' + ' '.join(f"{x:.2f} {y:.2f} {'l' if i else 'm'}" for i, (x, y) in enumerate(p)) + ' S')
        elif op[0] == 'rect':
            (a, b), (c, d) = pt(*op[1][:2]), pt(*op[1][2:])
            pdf.add(f'{_rgb(op[4])} rg {_rgb(op[2])} RG {op[3] * s:.2f} w {a:.2f} {d:.2f} {c - a:.2f} {b - d:.2f} re B')
        elif op[0] == 'arc':
            xa, ya, xb, yb = op[1]; cx, cy, rx, ry = (xa + xb) / 2, (ya + yb) / 2, (xb - xa) / 2, (yb - ya) / 2
            t = math.radians(op[2]); step = math.radians(op[3]) / 2; k = 4 / 3 * math.tan(step / 4)
            def on(u, v=0): return pt(cx + rx * (math.cos(u) - v * math.sin(u)), cy - ry * (math.sin(u) + v * math.cos(u)))
            path = '%.2f %.2f m' % on(t)
            for _ in range(2): path += ' %.2f %.2f %.2f %.2f %.2f %.2f c' % (*on(t, k), *on(t + step, -k), *on(t + step)); t += step
            pdf.add(f'{_rgb(op[4])} RG {op[5] * s:.2f} w {path} S')
        else:
            _, x, y, text, color, font, anchor, width, justify = op
            f = ('F4' if 'bold' in font else 'F3') if font[0] == 'Consolas' else 'F2' if 'bold' in font else 'F1'
            size = font[1] * PX * (.9 if f in ('F3', 'F4') else 1); text = text.translate(REPLACE)
            lines = _wrap(text, f, size, width) if width else text.split('\n'); step = size * 1.25; h = step * len(lines); w = max(_width(t, f, size) for t in lines)
            xl = x if 'w' in anchor else x - w / 2; yt = y if anchor.startswith('n') else y - h / 2
            for i, t in enumerate(lines):
                px, py = pt(xl if 'w' in anchor or justify == 'left' and len(lines) == 1 else xl + (w - _width(t, f, size)) / 2, yt + step * i + size * .95)
                pdf.text(px, py, t, f, size * s, color)

def alarm_pdf(title, summary, items, symbols):
    """bytes of the PDF: summary first, then one drawing per network (large networks continue on more pages)."""
    pdf = _Pdf(title); fit_w, fit_h = PAGE_W - 2 * MARGIN, PAGE_H - 2 * MARGIN - HEAD
    y = 0
    for raw in summary.split('\n'):
        head = raw.strip() and raw == raw.lstrip() and raw.split('(')[0].strip().isupper(); font = 'F2' if head else 'F1'
        for line in _wrap(raw.translate(REPLACE), font, 9.5, fit_w):
            if y < MARGIN + 14: pdf.page(); y = PAGE_H - MARGIN - HEAD
            indent = len(line) - len(line.lstrip()); pdf.text(MARGIN + indent * 4, y, line.lstrip(), font, 9.5); y -= 13
    for item in items:
        rec = Recorder(); draw_ladder(rec, [item], symbols); W, H = rec.size
        s = max(MIN_SCALE, min(MAX_SCALE, fit_w / W, fit_h / H)); vw, vh = fit_w / s, fit_h / s
        cols = 1 if W <= vw + 1 else math.ceil((W - OVERLAP) / (vw - OVERLAP)); rows = 1 if H <= vh + 1 else math.ceil((H - OVERLAP) / (vh - OVERLAP))
        for r in range(rows):
            for c in range(cols):
                pdf.page()
                if rows * cols > 1: pdf.text(PAGE_W - MARGIN - 190, PAGE_H - MARGIN + 4, f"{item['record']['net']}: part {r * cols + c + 1} of {rows * cols}", 'F1', 9)
                pdf.add(f'q {MARGIN} {MARGIN - 6} {fit_w} {fit_h + 6} re W n'); _draw(pdf, rec.ops, c * (vw - OVERLAP), r * (vh - OVERLAP), s); pdf.add('Q')
    return pdf.data()
