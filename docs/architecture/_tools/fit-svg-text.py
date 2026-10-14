# Hard guarantee against text overflow in the inline SVGs of an HTML doc:
# every <text> that sits inside a box/selfnote/lane-header rect gets textLength + lengthAdjust when its
# estimated width exceeds the free width. Works regardless of the viewer's font. Idempotent.
# Run: python3 -I docs/architecture/_tools/fit-svg-text.py <html-file>
import re, sys
SIZE = {"zl": 13, "bt": 12, "lt": 11.5, "bd": 10.5, "el": 10.5, "zs": 10.5, "ml": 10, "mn": 9.5, "chip": 9.5, "badge-t": 9.5}
BOLD = {"zl", "bt", "lt", "zs", "mn", "chip", "badge-t"}
def est(txt, cls):
    t = re.sub(r"&[a-z]+;", "x", txt); t = re.sub(r"<[^>]+>", "", t)
    f = 0.60 if cls in BOLD else 0.56
    up = sum(1 for ch in t if ch.isupper()) * 0.08
    return (len(t) * f + up) * SIZE.get(cls, 10.5)
def process(svg):
    rects = [(float(x), float(y), float(w), float(h)) for x, y, w, h in
             re.findall(r'<rect class="(?:box|selfnote|lh|chip-bg)[^"]*" x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg)]
    vb = float(re.search(r'viewBox="0 0 ([\d.]+)', svg).group(1))
    def fix(m):
        attrs, body = m.group(1), m.group(2)
        if "textLength" in attrs or "transform" in attrs: return m.group(0)
        cm = re.search(r'class="([^"]+)"', attrs); xm = re.search(r'\bx="([\d.]+)"', attrs); ym = re.search(r'\by="([\d.]+)"', attrs)
        if not (cm and xm and ym): return m.group(0)
        cls = cm.group(1).split()[0]; x = float(xm.group(1)); y = float(ym.group(1))
        anchor = re.search(r'text-anchor="(\w+)"', attrs); anchor = anchor.group(1) if anchor else ("middle" if cls == "lt" else "start")
        inside = [r for r in rects if r[0] <= x <= r[0] + r[2] and r[1] <= y <= r[1] + r[3] + 1]
        if inside:
            r = min(inside, key=lambda r: r[2] * r[3])
            if anchor == "start": avail = r[0] + r[2] - x - 5
            elif anchor == "end": avail = x - r[0] - 5
            else: avail = 2 * min(x - r[0], r[0] + r[2] - x) - 6
        else:
            avail = (vb - x - 4) if anchor == "start" else (x - 4 if anchor == "end" else 2 * min(x, vb - x) - 4)
        if est(body, cls) > avail and avail > 20:
            return f'<text{attrs} textLength="{avail:.0f}" lengthAdjust="spacingAndGlyphs">{body}</text>'
        return m.group(0)
    return re.sub(r'<text([^>]*)>(.*?)</text>', fix, svg, flags=re.S)
def main(path):
    s = open(path, encoding="utf-8").read()
    s = re.sub(r' textLength="[\d.]+" lengthAdjust="spacingAndGlyphs"', "", s)  # strip, then refit (idempotent)
    n = [0]
    def rep(m):
        out = process(m.group(0)); n[0] += out.count("textLength") - m.group(0).count("textLength"); return out
    s = re.sub(r"<svg .*?</svg>", rep, s, flags=re.S)
    open(path, "w", encoding="utf-8").write(s); print("fitted texts added:", n[0], "total textLength:", s.count("textLength"))
if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/architecture/v3-digital-workforce-architecture.html")
