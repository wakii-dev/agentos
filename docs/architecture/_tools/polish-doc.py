# Idempotent polish for the v3 HTML docs: wrap orphan tables (outside section.card) in a scrolling div,
# give chapter <h2> ids + make the TOC clickable, add an h4 rule, fix known label collisions.
# Run: python3 -I docs/architecture/_tools/polish-doc.py <html-file>
import re, sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
# 1) orphan tables
cards = [(m.start(), m.end()) for m in re.finditer(r'<section class="card">.*?</section>', s, re.S)]
def in_card(i): return any(a <= i < b for a, b in cards)
out = []; last = 0; n = 0
for m in re.finditer(r'<table[^>]*>.*?</table>', s, re.S):
    if in_card(m.start()) or s[max(0, m.start()-40):m.start()].rstrip().endswith('<div class="tablewrap">'): continue
    out.append(s[last:m.start()]); out.append('<div class="tablewrap">' + m.group(0) + '</div>'); last = m.end(); n += 1
out.append(s[last:]); s = "".join(out)
# 2) h2 ids + TOC anchors (chapters "N · title")
ids = {}
def h2id(m):
    num = m.group(1); ids[num] = f"ch{num}"; return f'<h2 id="ch{num}">{num} ·'
s = re.sub(r'<h2>(\d+) ·', h2id, s)
for num in re.findall(r'<h2 id="ch(\d+)">', s): ids[num] = f"ch{num}"
toc = re.search(r'(<h2[^>]*>(?:Mục lục|Table of contents|Contents)</h2>\s*<section class="card">\s*<ol>)(.*?)(</ol>)', s, re.S)
if toc:
    items = re.findall(r'<li>(.*?)</li>', toc.group(2), re.S); k = 0; new = []
    for it in items:
        k += 1; txt = re.sub(r'^<a[^>]*>|</a>$', '', it.strip())
        new.append(f'<li><a href="#ch{k}">{txt}</a></li>' if str(k) in ids else f'<li>{txt}</li>')
    s = s[:toc.start(2)] + "\n      " + "\n      ".join(new) + "\n    " + s[toc.end(2):]
# 3) css additions
if ".tablewrap" not in s:
    s = s.replace("</style>", "  .tablewrap { overflow-x: auto; margin: 12px 0; }\n  h4 { font-size: 15px; margin: 18px 0 6px; }\n  .wrap h2 a, .wrap li a { color: inherit; }\n</style>", 1)
# 4) known label fixes (state machine) — VI and EN variants
s = s.replace('<text class="el" x="563" y="84">deprecate</text>', '<text class="el" x="550" y="76">deprecate</text>')
s = s.replace('5 · build_persona_bundle', '5 · build_<wbr>persona_<wbr>bundle')
open(p, "w", encoding="utf-8").write(s)
print("polished:", p, "| tables wrapped:", n, "| chapters:", len(ids), "| toc:", bool(toc))
