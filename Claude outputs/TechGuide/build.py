"""Assemble parts/*.html into guide.html (numbered chapters, figures, tables, TOC) and print it
to PDF with headless Chrome.   python3 build.py [--no-pdf]

In the parts:  <h1 id="ch-x">, <h2 id="s-x">  are numbered;  <figure id="f-x">  and
<div class="tbl" id="t-x">  get "รูปที่ N" / "ตารางที่ N" in their caption;  <a class="ref" href="#f-x"></a>
is filled with "รูปที่ N" (or ตารางที่ / บทที่ / หัวข้อ).
"""
import glob
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_HTML = os.path.join(HERE, "guide.html")
OUT_PDF = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../TechGuide-COE2026-15.pdf"))
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

CSS = r"""
@font-face { font-family: "Sarabun"; src: url("fonts/Sarabun-Regular.ttf"); font-weight: 400; }
@font-face { font-family: "Sarabun"; src: url("fonts/Sarabun-Bold.ttf"); font-weight: 700; }
@page { size: A4; margin: 17mm 17mm 18mm 17mm;
  @bottom-center { content: counter(page); font-family: "Sarabun"; font-size: 8.5pt; color: #898781; } }
@page :first { @bottom-center { content: none; } }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; font-family: "Sarabun", sans-serif; font-size: 10.4pt; line-height: 1.62; color: #1d2733; }
h1 { font-size: 20pt; line-height: 1.45; color: #2b3d4f; margin: 0 0 4pt; padding-top: 8pt; break-before: page; }
h1 .no { display: inline-block; width: 100%; font-size: 10.5pt; line-height: 1.6; color: #2a78d6; letter-spacing: 0.5pt; margin-bottom: 2pt; }
h1 + .lead { font-size: 10.8pt; color: #52514e; margin: 0 0 12pt; border-bottom: 0.75pt solid #e1e0d9; padding-bottom: 8pt; }
h2 { font-size: 13.5pt; line-height: 1.5; color: #2b3d4f; margin: 14pt 0 5pt; padding-top: 3pt; break-after: avoid; }
h2 .no { color: #2a78d6; margin-right: 2pt; }
h3 { font-size: 11pt; line-height: 1.55; color: #33495d; margin: 10pt 0 3pt; padding-top: 2pt; break-after: avoid; }
p { margin: 0 0 6.5pt; }
ul, ol { margin: 2pt 0 7pt; padding-left: 18pt; }
li { margin: 0 0 2.5pt; }
code { font-family: Menlo, "Sarabun", monospace; font-size: 8.4pt; background: #f1f3f6; padding: 0.3pt 2.2pt; border-radius: 2pt; color: #1d2733; }
pre { font-family: Menlo, "Sarabun", monospace; font-size: 7.7pt; line-height: 1.42; background: #f6f7f9; border-left: 2.5pt solid #c9ced6;
  padding: 6pt 8pt; margin: 5pt 0 9pt; white-space: pre-wrap; word-break: break-word; break-inside: avoid; }
pre .c { color: #6b7280; }
pre .src { display: block; color: #898781; font-size: 7.2pt; margin-bottom: 3pt; }
pre.wide { font-size: 6.9pt; }                     /* boxes with a line of ~100 characters */
.eq { text-align: center; font-size: 11pt; margin: 6pt 0 8pt; }
.eq i, i.v { font-family: "Times New Roman", serif; font-size: 11.5pt; }
.box { border-left: 3pt solid; padding: 7pt 10pt 4pt; margin: 8pt 0 10pt; break-inside: avoid; border-radius: 0 3pt 3pt 0; }
.box > b.t { display: block; margin-bottom: 2pt; }
.why { border-color: #2a78d6; background: #f3f7fd; }
.warn { border-color: #eb6834; background: #fdf5f1; }
.key { border-color: #1baf7a; background: #f0faf5; }
figure { margin: 8pt 0 12pt; padding-top: 3pt; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; display: block; margin: 0 auto; }
figcaption, .tcap { font-size: 9pt; color: #52514e; margin-top: 4pt; line-height: 1.6; text-align: center; }
figcaption b, .tcap b { color: #1d2733; }
.tbl { margin: 6pt 0 11pt; padding-top: 3pt; break-inside: avoid; }
.tcap { margin: 0 0 3pt; }
table.data { width: 100%; border-collapse: collapse; font-size: 8.9pt; line-height: 1.55; }
table.data th, table.data td { border: 0.6pt solid #d3d7de; padding: 2.6pt 5pt; vertical-align: top; text-align: left; }
table.data th { background: #eef1f5; color: #2b3d4f; }
table.data td.n, table.data th.n { text-align: right; white-space: nowrap; }
table.data td.c, table.data th.c { text-align: center; }
table.data tr.hl td { background: #f3f7fd; }
.cols { display: flex; gap: 12pt; align-items: flex-start; }
.cols > * { flex: 1; }
svg.dia { width: 100%; height: auto; font-family: "Sarabun", sans-serif; }
.cover { height: 255mm; display: flex; flex-direction: column; justify-content: center; }
.cover .kicker { font-size: 11pt; color: #2a78d6; letter-spacing: 1pt; }
.cover h1 { break-before: auto; font-size: 30pt; line-height: 1.4; margin: 6pt 0 10pt; padding-top: 0; }
.cover .sub { font-size: 14pt; color: #52514e; margin-bottom: 26pt; }
.cover .meta { font-size: 10pt; color: #52514e; border-top: 0.75pt solid #e1e0d9; padding-top: 10pt; }
nav.toc { columns: 1; font-size: 10pt; }
nav.toc ol { list-style: none; padding-left: 0; margin: 0; }
nav.toc > ol > li { margin: 6pt 0 2pt; font-weight: 700; }
nav.toc li ol li { font-weight: 400; margin: 1pt 0 0 18pt; }
nav.toc a { color: #1d2733; text-decoration: none; }
nav.toc .no { color: #2a78d6; display: inline-block; min-width: 26pt; }
a { color: #1f5fa8; text-decoration: none; }
.small { font-size: 9pt; color: #52514e; }
.nobreak { break-inside: avoid; }
/* STYLE.md: บทนี้ตอบคำถามอะไร / ปัญหา-หลักการ-ตัวเลขจริง / ข้ามได้ / คำถามทบทวน */
.ask { border-color: #2b3d4f; background: #f4f5f7; }
.ask ol { margin: 1pt 0 3pt; }
b.k { color: #2b3d4f; margin-right: 2pt; }
.skip { border: 0.8pt dashed #b9bec7; border-radius: 3pt; background: #fbfbfc; padding: 15pt 9pt 3pt;
  margin: 8pt 0 10pt; position: relative; }
.skip::before { content: "ข้ามได้ถ้าอ่านรอบแรก"; position: absolute; top: 2.5pt; left: 9pt; font-size: 8pt;
  color: #898781; letter-spacing: 0.3pt; }
.skip pre { background: #f1f3f6; }
.skip table + p, .skip pre + p { margin-top: 6pt; }
table.code-ex td:first-child { white-space: nowrap; font-family: Menlo, monospace; font-size: 7.4pt; color: #1d2733; }
.qa { border-top: 1.2pt solid #2b3d4f; margin-top: 16pt; padding-top: 3pt; }
.qa > b.t { display: block; font-size: 11pt; color: #2b3d4f; margin-bottom: 2pt; }
.qa .q { font-weight: 700; margin: 7pt 0 1pt; }
.qa .a { margin: 0 0 4pt 13pt; color: #33495d; }
"""


def build():
    parts = sorted(glob.glob(os.path.join(HERE, "parts", "*.html")))
    body = "\n".join(open(p, encoding="utf-8").read() for p in parts)

    # number chapters / sections, collect the TOC
    names, toc, ch, sec = {}, [], 0, 0
    dup = []                                       # an id used twice: links would jump to the first

    def head(m):
        nonlocal ch, sec
        tag, hid, inner = m.group(1), m.group(2), m.group(3)
        if hid in names:
            dup.append(hid)
        if tag == "h1" and hid.startswith("app"):          # appendix: no chapter number, sections ก ข ค
            ch, sec = "ภาคผนวก", 0
            names[hid] = "ภาคผนวก"
            toc.append((hid, "", re.sub("<[^>]+>", "", inner), []))
            return f'<h1 id="{hid}">{inner}</h1>'
        if tag == "h2" and ch == "ภาคผนวก":
            letter = "กขคงจฉ"[sec]
            sec += 1
            names[hid] = f"ภาคผนวก {letter}"
            toc[-1][3].append((hid, letter, re.sub("<[^>]+>", "", inner)))
            return f'<h2 id="{hid}"><span class="no">{letter}</span> {inner}</h2>'
        if tag == "h1":
            ch += 1
            sec = 0
            names[hid] = f"บทที่ {ch}"
            toc.append((hid, f"{ch}", re.sub("<[^>]+>", "", inner), []))
            return f'<h1 id="{hid}"><span class="no">บทที่ {ch}&nbsp;</span>{inner}</h1>'
        sec += 1
        names[hid] = f"หัวข้อ {ch}.{sec}"
        toc[-1][3].append((hid, f"{ch}.{sec}", re.sub("<[^>]+>", "", inner)))
        return f'<h2 id="{hid}"><span class="no">{ch}.{sec}</span> {inner}</h2>'

    body = re.sub(r'<(h1|h2) id="([^"]+)">(.*?)</\1>', head, body, flags=re.S)

    # number figures and tables
    nf = nt = 0

    def fig(m):
        nonlocal nf
        nf += 1
        if m.group(1) in names:
            dup.append(m.group(1))
        names[m.group(1)] = f"รูปที่ {nf}"
        return m.group(0)

    def tab(m):
        nonlocal nt
        nt += 1
        if m.group(1) in names:
            dup.append(m.group(1))
        names[m.group(1)] = f"ตารางที่ {nt}"
        return m.group(0)

    body = re.sub(r'<figure id="([^"]+)"', fig, body)
    body = re.sub(r'<div class="tbl[^"]*" id="([^"]+)"', tab, body)
    body = re.sub(r'(<figure id="([^"]+)".*?<figcaption>)', lambda m: m.group(1) + f"<b>{names[m.group(2)]}</b> ", body, flags=re.S)
    body = re.sub(r'(<div class="tbl[^"]*" id="([^"]+)">\s*<div class="tcap">)', lambda m: m.group(1) + f"<b>{names[m.group(2)]}</b> ", body)

    missing = []

    def ref(m):
        k = m.group(1)
        if k not in names:
            missing.append(k)
            return f'<a href="#{k}">[??{k}]</a>'
        return f'<a href="#{k}">{names[k]}</a>'

    body = re.sub(r'<a class="ref" href="#([^"]+)"></a>', ref, body)
    if missing:
        print("UNRESOLVED REFS:", missing)
    if dup:
        print("DUPLICATE IDS:", dup)

    toc_html = ['<nav class="toc"><ol>']
    for hid, no, title, subs in toc:
        toc_html.append(f'<li><a href="#{hid}"><span class="no">{no}</span>{title}</a><ol>')
        for sid, sno, stitle in subs:
            toc_html.append(f'<li><a href="#{sid}"><span class="no">{sno}</span>{stitle}</a></li>')
        toc_html.append("</ol></li>")
    toc_html.append("</ol></nav>")
    body = body.replace("<!--TOC-->", "\n".join(toc_html))

    html = (f'<!DOCTYPE html><html lang="th"><head><meta charset="utf-8">'
            f'<title>AI Electronic Components Tester — คู่มือเทคนิค</title><style>{CSS}</style></head>'
            f'<body>{body}</body></html>')
    open(OUT_HTML, "w", encoding="utf-8").write(html)
    print(f"guide.html: {ch} chapters, {nf} figures, {nt} tables")


def pdf():
    cmd = [CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
           "--generate-pdf-document-outline", "--run-all-compositor-stages-before-draw",
           "--virtual-time-budget=15000", f"--print-to-pdf={OUT_PDF}", "file://" + OUT_HTML]
    subprocess.run(cmd, check=True, capture_output=True)
    info = subprocess.run(["pdfinfo", OUT_PDF], capture_output=True, text=True).stdout
    pages = re.search(r"Pages:\s+(\d+)", info)
    print("PDF:", OUT_PDF, "pages", pages.group(1) if pages else "?")


if __name__ == "__main__":
    build()
    if "--no-pdf" not in sys.argv:
        pdf()
