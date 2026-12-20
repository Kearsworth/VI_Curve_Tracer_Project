"""Checks of the order's done criteria (tools/orders/2026-12-18_techguide.md §5) that a script can do.

    python3 check.py                 # every part
    python3 check.py parts/01_overview.html

- code boxes: every line of <pre><span class="src">FILE — name()</span>…</pre> is in FILE verbatim
  (a '# …' or '// …' line marks a cut; a trailing '# → …' is an annotation)
- main text (parts before the appendix) has none of the banned old values; "เดิม" and years are listed
  for a person to look at (history belongs in appendix ง)
- every figcaption starts with "สังเกต:", every figure and table is referenced, every image exists
- every chapter opens with the ask box and closes with review questions
Exit code 1 if anything fails (the "look at" list doesn't count).
"""
import glob
import html
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../..")) + "/"
BANNED = ["221.4", "188 ข้อ", "188 test", "52/52", "100 pF ชั่วคราว", "4–6 V", "4-6 V"]


def text_of(fragment):
    return html.unescape(re.sub(r"<[^>]+>", "", fragment))


def check_code(name, src):
    bad = 0
    for m in re.finditer(r'<pre[^>]*><span class="src">(.*?)</span>(.*?)</pre>', src, re.S):
        label, body = m.group(1), html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))
        path = re.match(r"([\w./-]+\.(?:py|ino|txt))", label).group(1)
        code = open(REPO + path, encoding="utf-8").read().splitlines()
        stripped = {ln.rstrip() for ln in code}
        nocomment = {re.sub(r"\s+(#|//).*$", "", ln).rstrip() for ln in code}
        for line in body.splitlines():
            if not line.strip() or line.strip().startswith(("# …", "// …")):
                continue
            ln = re.sub(r"\s+(#|//) →.*$", "", line).rstrip()
            if ln not in stripped and ln not in nocomment:
                bad += 1
                print(f"  {name}: code line not in {path}: {ln.strip()[:90]}")
    return bad


def main(paths):
    allparts = sorted(glob.glob(os.path.join(HERE, "parts", "*.html")))
    every = "\n".join(open(p, encoding="utf-8").read() for p in allparts)
    refs = set(re.findall(r'<a class="ref" href="#([^"]+)"></a>', every))
    fails, look = 0, []
    for p in paths:
        name = os.path.basename(p)
        src = open(p, encoding="utf-8").read()
        fails += check_code(name, src)
        appendix = name.startswith("10_")
        if not appendix:
            body = text_of(re.sub(r"<!--.*?-->", "", src, flags=re.S))
            for b in BANNED:
                for m in re.finditer(re.escape(b), body):
                    fails += 1
                    print(f"  {name}: banned '{b}': …{body[max(0, m.start() - 40):m.end() + 40]}…".replace("\n", " "))
            for m in re.finditer(r"เดิม|20\d\d", body):
                look.append(f"{name}: …{body[max(0, m.start() - 50):m.end() + 50]}…".replace("\n", " "))
        for m in re.finditer(r"<figcaption>(.*?)</figcaption>", src, re.S):
            if not text_of(m.group(1)).strip().startswith("สังเกต:"):
                fails += 1
                print(f"  {name}: caption without 'สังเกต:': {text_of(m.group(1))[:60]}")
        for fid in re.findall(r'<figure id="([^"]+)"', src) + re.findall(r'<div class="tbl[^"]*" id="([^"]+)"', src):
            if fid not in refs:
                fails += 1
                print(f"  {name}: {fid} is never referenced")
        for img in re.findall(r'<img src="([^"]+)"', src):
            if not os.path.exists(os.path.join(HERE, img)):
                fails += 1
                print(f"  {name}: missing image {img}")
        for h1 in re.findall(r'<h1 id="(ch-[^"]+)"', src):
            if 'class="box ask"' not in src or 'class="qa"' not in src:
                fails += 1
                print(f"  {name}: chapter {h1} lacks the ask box or the review questions")
    for item in look:
        print("  look at:", item)
    print(f"{len(paths)} part(s): {fails} failure(s), {len(look)} line(s) to look at")
    return 1 if fails else 0


if __name__ == "__main__":
    args = sys.argv[1:] or sorted(glob.glob(os.path.join(HERE, "parts", "*.html")))
    sys.exit(main([os.path.abspath(a) for a in args]))
