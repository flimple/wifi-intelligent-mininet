"""Petit moteur de mise en page python-docx commun aux trois documents."""
import os

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ACCENT = RGBColor(0x1F, 0x4E, 0x8C)
ACCENT_HEX = '1F4E8C'
LIGHT_HEX = 'E8EEF7'
ZEBRA_HEX = 'F6F8FB'
INK = RGBColor(0x19, 0x19, 0x19)
MUTED = RGBColor(0x55, 0x55, 0x55)
FONT = 'Calibri'
MONO = 'Consolas'


def _set_cell_bg(cell, hexcolor):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), hexcolor)
    tcPr.append(shd)


def _cell_margins(table, top=50, bottom=50, left=90, right=90):
    tblPr = table._tbl.tblPr
    mar = OxmlElement('w:tblCellMar')
    for k, v in (('top', top), ('left', left), ('bottom', bottom), ('right', right)):
        e = OxmlElement('w:' + k)
        e.set(qn('w:w'), str(v))
        e.set(qn('w:type'), 'dxa')
        mar.append(e)
    tblPr.append(mar)


def _borders(table, color='B8C4D6'):
    tblPr = table._tbl.tblPr
    b = OxmlElement('w:tblBorders')
    for k in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        e = OxmlElement('w:' + k)
        e.set(qn('w:val'), 'single')
        e.set(qn('w:sz'), '4')
        e.set(qn('w:space'), '0')
        e.set(qn('w:color'), color)
        b.append(e)
    tblPr.append(b)


def _fixed_grid(table, widths_cm):
    tblPr = table._tbl.tblPr
    lay = OxmlElement('w:tblLayout')
    lay.set(qn('w:type'), 'fixed')
    tblPr.append(lay)
    tw = OxmlElement('w:tblW')
    tw.set(qn('w:w'), str(int(sum(widths_cm) * 567)))
    tw.set(qn('w:type'), 'dxa')
    for old in tblPr.findall(qn('w:tblW')):
        tblPr.remove(old)
    tblPr.append(tw)
    grid = table._tbl.tblGrid
    for i, gc in enumerate(grid.findall(qn('w:gridCol'))):
        gc.set(qn('w:w'), str(int(widths_cm[i] * 567)))


def _repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement('w:tblHeader')
    e.set(qn('w:val'), 'true')
    trPr.append(e)


def _no_split(row):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement('w:cantSplit'))


def _field(paragraph, instr, placeholder=''):
    r = paragraph.add_run()
    b = OxmlElement('w:fldChar')
    b.set(qn('w:fldCharType'), 'begin')
    r._r.append(b)
    r2 = paragraph.add_run()
    t = OxmlElement('w:instrText')
    t.set(qn('xml:space'), 'preserve')
    t.text = instr
    r2._r.append(t)
    r3 = paragraph.add_run()
    s = OxmlElement('w:fldChar')
    s.set(qn('w:fldCharType'), 'separate')
    r3._r.append(s)
    paragraph.add_run(placeholder)
    r4 = paragraph.add_run()
    e = OxmlElement('w:fldChar')
    e.set(qn('w:fldCharType'), 'end')
    r4._r.append(e)


def _bottom_border(paragraph, color=ACCENT_HEX, sz=8):
    pPr = paragraph._p.get_or_add_pPr()
    bdr = OxmlElement('w:pBdr')
    b = OxmlElement('w:bottom')
    b.set(qn('w:val'), 'single')
    b.set(qn('w:sz'), str(sz))
    b.set(qn('w:space'), '4')
    b.set(qn('w:color'), color)
    bdr.append(b)
    pPr.append(bdr)


class Doc(object):
    """Numérotation automatique des titres, tableaux et figures."""

    def __init__(self, title, short):
        self.d = Document()
        self.short = short
        self.title = title
        self.h = [0, 0, 0]
        self.ntab = 0
        self.nfig = 0
        self.annex = False
        self._styles()
        sec = self.d.sections[0]
        sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
        sec.top_margin = sec.bottom_margin = Cm(2.3)
        sec.left_margin = sec.right_margin = Cm(2.2)

    # ------------------------------------------------------------ styles ----
    def _styles(self):
        st = self.d.styles
        n = st['Normal']
        n.font.name = FONT
        n.font.size = Pt(11)
        n.font.color.rgb = INK
        n.element.rPr.rFonts.set(qn('w:eastAsia'), FONT)
        n.paragraph_format.space_after = Pt(6)
        n.paragraph_format.line_spacing = 1.12
        for lvl, size, before, after in ((1, 17, 18, 8), (2, 13.5, 14, 5), (3, 11.5, 10, 4)):
            h = st['Heading %d' % lvl]
            h.font.name = FONT
            h.element.rPr.rFonts.set(qn('w:ascii'), FONT)
            h.element.rPr.rFonts.set(qn('w:hAnsi'), FONT)
            h.font.size = Pt(size)
            h.font.bold = True
            h.font.italic = False
            h.font.color.rgb = ACCENT if lvl < 3 else INK
            pf = h.paragraph_format
            pf.space_before, pf.space_after = Pt(before), Pt(after)
            pf.keep_with_next = True
        for lvl in (1, 2, 3):
            try:
                t = st['TOC %d' % lvl]
            except KeyError:
                t = st.add_style('TOC %d' % lvl, 1)
            t.font.name = FONT
            t.font.size = Pt(11 if lvl == 1 else 10.5)
            t.font.bold = lvl == 1
            t.paragraph_format.left_indent = Cm(0.6 * (lvl - 1))
            t.paragraph_format.space_after = Pt(2 if lvl > 1 else 4)
            t.paragraph_format.space_before = Pt(6 if lvl == 1 else 0)
        cap = st['Caption']
        cap.font.name = FONT
        cap.font.size = Pt(9.5)
        cap.font.italic = True
        cap.font.bold = False
        cap.font.color.rgb = MUTED

    # -------------------------------------------------------------- cover ----
    def cover(self, kicker, title, subtitle, lines, footer):
        d = self.d
        for _ in range(3):
            d.add_paragraph()
        p = d.add_paragraph()
        r = p.add_run(kicker.upper())
        r.font.size, r.font.bold, r.font.color.rgb = Pt(11), True, ACCENT
        p = d.add_paragraph()
        r = p.add_run(title)
        r.font.size, r.font.bold = Pt(28), True
        p.paragraph_format.space_after = Pt(4)
        p = d.add_paragraph()
        r = p.add_run(subtitle)
        r.font.size, r.font.color.rgb = Pt(15), MUTED
        _bottom_border(p, sz=16)
        p.paragraph_format.space_after = Pt(30)
        for label, value in lines:
            p = d.add_paragraph()
            r = p.add_run(label + ' : ')
            r.font.bold, r.font.color.rgb = True, MUTED
            p.add_run(value)
            p.paragraph_format.space_after = Pt(3)
        for _ in range(8):
            d.add_paragraph()
        p = d.add_paragraph()
        r = p.add_run(footer)
        r.font.size, r.font.color.rgb = Pt(10), MUTED
        self.page_break()
        self._header_footer()

    def _header_footer(self):
        sec = self.d.sections[0]
        sec.different_first_page_header_footer = True
        hp = sec.header.paragraphs[0]
        hp.text = ''
        r = hp.add_run(self.short)
        r.font.size, r.font.color.rgb = Pt(8.5), MUTED
        _bottom_border(hp, color='B8C4D6', sz=4)
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = fp.add_run('Page ')
        r.font.size, r.font.color.rgb = Pt(9), MUTED
        _field(fp, 'PAGE', '1')
        r = fp.add_run(' / ')
        r.font.size, r.font.color.rgb = Pt(9), MUTED
        _field(fp, 'NUMPAGES', '1')

    def toc(self, title='Table des matières', levels='1-2'):
        p = self.d.add_paragraph()
        r = p.add_run(title)
        r.font.size, r.font.bold, r.font.color.rgb = Pt(17), True, ACCENT
        _bottom_border(p)
        p = self.d.add_paragraph()
        _field(p, 'TOC \\o "%s" \\h \\z \\u' % levels, 'Mettre à jour la table (F9).')
        self.page_break()

    def page_break(self):
        self.d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ------------------------------------------------------------- titles ----
    def h1(self, text, numbered=True, new_page=True):
        if numbered:
            self.h = [self.h[0] + 1, 0, 0]
            label = ('Annexe %s — ' % chr(64 + self.h[0])) if self.annex else '%d. ' % self.h[0]
            text = label + text
        h = self.d.add_heading(text, 1)
        h.paragraph_format.page_break_before = bool(new_page)

    def start_annexes(self):
        self.annex = True
        self.h = [0, 0, 0]

    def h2(self, text):
        self.h[1] += 1
        self.h[2] = 0
        pre = chr(64 + self.h[0]) if self.annex else str(self.h[0])
        self.d.add_heading('%s.%d %s' % (pre, self.h[1], text), 2)

    def h3(self, text):
        self.h[2] += 1
        pre = chr(64 + self.h[0]) if self.annex else str(self.h[0])
        self.d.add_heading('%s.%d.%d %s' % (pre, self.h[1], self.h[2], text), 3)

    # --------------------------------------------------------------- text ----
    def p(self, text, bold_lead=None, italic=False, size=None, after=None, align=None):
        para = self.d.add_paragraph()
        if bold_lead:
            r = para.add_run(bold_lead + ' ')
            r.bold = True
        self._rich(para, text, italic, size)
        if after is not None:
            para.paragraph_format.space_after = Pt(after)
        if align == 'justify':
            para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        return para

    def _rich(self, para, text, italic=False, size=None):
        """**gras** et `code` en ligne."""
        import re
        for part in re.split(r'(\*\*[^*]+\*\*|`[^`]+`)', text):
            if not part:
                continue
            if part.startswith('**'):
                r = para.add_run(part[2:-2])
                r.bold = True
            elif part.startswith('`'):
                r = para.add_run(part[1:-1])
                r.font.name = MONO
                r.font.size = Pt((size or 11) - 1.5)
                r.font.color.rgb = RGBColor(0x8A, 0x1C, 0x3B)
                continue
            else:
                r = para.add_run(part)
            r.italic = italic
            if size:
                r.font.size = Pt(size)

    def bullets(self, items, style='List Bullet'):
        for it in items:
            para = self.d.add_paragraph(style=style)
            para.paragraph_format.space_after = Pt(2)
            if isinstance(it, tuple):
                n = len(para.runs)
                self._rich(para, it[0] + ' ')
                for r in para.runs[n:]:
                    r.bold = True
                self._rich(para, it[1])
            else:
                self._rich(para, it)
        self.d.paragraphs[-1].paragraph_format.space_after = Pt(8)

    def numbered(self, items):
        for i, it in enumerate(items, 1):
            para = self.d.add_paragraph()
            pf = para.paragraph_format
            pf.left_indent, pf.first_line_indent, pf.space_after = Cm(0.9), Cm(-0.6), Pt(2)
            r = para.add_run('%d.\t' % i)
            r.bold = True
            r.font.color.rgb = ACCENT
            pf.tab_stops.add_tab_stop(Cm(0.9))
            self._rich(para, it)
        self.d.paragraphs[-1].paragraph_format.space_after = Pt(8)

    def callout(self, title, text, color='E8EEF7', edge=ACCENT_HEX):
        t = self.d.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        c = t.rows[0].cells[0]
        _fixed_grid(t, [16.6])
        c.width = Cm(16.6)
        _set_cell_bg(c, color)
        tcPr = c._tc.get_or_add_tcPr()
        b = OxmlElement('w:tcBorders')
        e = OxmlElement('w:left')
        e.set(qn('w:val'), 'single')
        e.set(qn('w:sz'), '24')
        e.set(qn('w:color'), edge)
        b.append(e)
        tcPr.append(b)
        _cell_margins(t, 100, 100, 160, 160)
        para = c.paragraphs[0]
        r = para.add_run(title)
        r.bold = True
        r.font.color.rgb = ACCENT
        r.font.size = Pt(10.5)
        for line in (text if isinstance(text, list) else [text]):
            q = c.add_paragraph()
            q.paragraph_format.space_after = Pt(2)
            self._rich(q, line, size=10.5)
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    def code(self, text):
        t = self.d.add_table(rows=1, cols=1)
        c = t.rows[0].cells[0]
        _fixed_grid(t, [16.6])
        c.width = Cm(16.6)
        _set_cell_bg(c, 'F4F4F4')
        _cell_margins(t, 80, 80, 140, 140)
        _borders(t, 'DDDDDD')
        lines = text.strip('\n').split('\n')
        para = c.paragraphs[0]
        for i, line in enumerate(lines):
            r = para.add_run(line)
            r.font.name = MONO
            r.font.size = Pt(8.5)
            if i < len(lines) - 1:
                r.add_break()
        para.paragraph_format.space_after = Pt(0)
        para.paragraph_format.line_spacing = 1.0
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    # -------------------------------------------------------------- table ----
    def table(self, header, rows, caption=None, widths=None, size=9.5, first_bold=True, align=None):
        if caption:
            self.ntab += 1
            cp = self.d.add_paragraph(style='Caption')
            r = cp.add_run('Tableau %d — %s' % (self.ntab, caption))
            r.italic = False
            r.bold = True
            r.font.color.rgb = ACCENT
            cp.paragraph_format.keep_with_next = True
            cp.paragraph_format.space_after = Pt(3)
        t = self.d.add_table(rows=1, cols=len(header))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        _borders(t)
        _cell_margins(t)
        total = 16.6
        widths = widths or [total / len(header)] * len(header)
        scale = total / sum(widths)
        widths = [w * scale for w in widths]
        _fixed_grid(t, widths)
        for i, h in enumerate(header):
            c = t.rows[0].cells[i]
            c.width = Cm(widths[i])
            _set_cell_bg(c, ACCENT_HEX)
            para = c.paragraphs[0]
            r = para.add_run(h)
            r.bold = True
            r.font.size = Pt(size)
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            para.paragraph_format.space_after = Pt(0)
            para.paragraph_format.keep_with_next = True
        _repeat_header(t.rows[0])
        for k, row in enumerate(rows):
            cells = t.add_row().cells
            _no_split(t.rows[-1])
            for i, v in enumerate(row):
                c = cells[i]
                c.width = Cm(widths[i])
                if k % 2 == 1:
                    _set_cell_bg(c, ZEBRA_HEX)
                para = c.paragraphs[0]
                para.paragraph_format.space_after = Pt(0)
                para.paragraph_format.line_spacing = 1.0
                if align and align[i] == 'r':
                    para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                elif align and align[i] == 'c':
                    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                text = str(v)
                bold = first_bold and i == 0
                if text.startswith('!'):
                    text, bold = text[1:], True
                start = len(para.runs)
                self._rich(para, text, size=size)
                for r in para.runs[start:]:
                    r.font.size = Pt(size) if r.font.name != MONO else Pt(size - 1)
                    if bold:
                        r.bold = True
        sp = self.d.add_paragraph()
        sp.paragraph_format.space_after = Pt(6)
        return t

    def figure(self, path, caption, width_cm=16.0):
        self.nfig += 1
        para = self.d.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.keep_with_next = True
        para.add_run().add_picture(path, width=Cm(width_cm))
        cp = self.d.add_paragraph(style='Caption')
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = cp.add_run('Figure %d — ' % self.nfig)
        r.bold = True
        r.italic = False
        cp.add_run(caption)
        cp.paragraph_format.space_after = Pt(10)

    def save(self, path):
        self.d.core_properties.title = self.title
        self.d.save(path)
        return path


def fmt(v, n=3):
    return ('%.' + str(n) + 'f') % v


def pm(t, n=3):
    """(moyenne, écart-type) -> 'm ± s'."""
    if t is None:
        return '—'
    return '%s ± %s' % (fmt(t[0], n), fmt(t[1], n))
