#!/usr/bin/env python3
"""도면 출력용 PDF — A4 가로, 도면을 쪽 가득(옆 글은 다음 쪽), 도면 글씨 조금 크게.

쪽 구성
  평면 도면(A-00·E-01·E-02·E-03·E-05·E-06): 1쪽 = 도면(평면·치수·축선만, 글씨 ×FS) / 2쪽 = 목록·범례·주석
  E-04-2 배선 평면도: 1쪽 = 평면 / 2쪽 = 범례·설명
  E-04 계통도: 세로로 긴 표를 A4 가로 여러 쪽으로 나눔(빈 줄에서 자름)
"""
import re, subprocess, tempfile, pathlib, html
import numpy as np
from PIL import Image

PW, PH, M, TOP = 297.0, 210.0, 5.0, 8.0     # 쪽(mm) · 여백 · 제목 띠
FS = 1.18                                    # (예전) 1쪽 도면 글씨 배율
MIN_MM = 1.9                                 # 1쪽 도면 가장 작은 글씨 — 종이 위 높이(mm), 2026-12-02 키움
LAST = {}                                    # 도면별 확대 결과(옮긴 수·못 피한 겹침) — 확인용


def big_text(svg, region, tag):
    """1쪽 도면 글씨 키우기 + 겹침 피하기(enlarge_text) — 종이 위 MIN_MM 이상."""
    from enlarge_text import enlarge
    k = min(AW / region[2], AH / region[3])      # mm / 도면 단위
    r = enlarge(svg, region, MIN_MM / k)
    LAST[tag] = {"units": r["n"], "moved": r["moved"], "conflicts": r["conflicts"], "hidden": r["hidden"]}
    return r["svg"]


def vbox(svg):
    return [float(v) for v in re.search(r'viewBox="([-\d.\s]+)"', svg).group(1).split()]


def title_of(svg):
    for m in re.finditer(r'<text[^>]*>([^<]{6,})</text>', svg):
        t = html.unescape(m.group(1)).strip()
        if "계룡삼환" in t or t.startswith("E-0") or "도면" in t:
            return t
    return ""


def scale_fonts(svg, k):
    f = lambda m: f"{m.group(1)}{float(m.group(2)) * k:.1f}{m.group(3)}"
    svg = re.sub(r'(font-size:\s*)([\d.]+)(px)', f, svg)
    return re.sub(r'(font-size=")([\d.]+)(")', f, svg)


def inner(svg):
    svg = re.sub(r'<\?xml[^>]*\?>', '', svg)
    return re.sub(r'<!DOCTYPE[^>]*>', '', svg).strip()


def nest(svg, region, x, y, w, h):
    """region(도면 좌표 x0,y0,w0,h0)을 쪽의 (x,y,w,h) mm 상자에 비율 유지로 넣는다."""
    s = inner(svg)
    m = re.match(r'<svg\b[^>]*>', s)
    attrs = m.group(0)
    keep = " ".join(a for a in re.findall(r'\s(xmlns(?::\w+)?="[^"]*")', attrs))
    rx, ry, rw, rh = region
    k = min(w / rw, h / rh)                     # 비율 유지, 칸 안에서 가운데(가로)·위 정렬
    vw, vh = rw * k, rh * k
    x += (w - vw) / 2
    head = f'<svg {keep} x="{x:.2f}" y="{y:.2f}" width="{vw:.2f}" height="{vh:.2f}" viewBox="{rx} {ry} {rw} {rh}" overflow="hidden">'
    return head + s[m.end():]


def page(parts, title, sub, out):
    body = "".join(parts)
    t = html.escape(title)
    doc = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{PW}mm" height="{PH}mm" viewBox="0 0 {PW} {PH}">'
           f'<rect width="{PW}" height="{PH}" fill="#fff"/>'
           f'<text x="{M}" y="{M + 4.2}" style="font-family:sans-serif;font-size:4.6px;font-weight:800;fill:#111">{t}</text>'
           f'<text x="{PW - M}" y="{M + 4.2}" style="font-family:sans-serif;font-size:3.4px;font-weight:600;fill:#555;text-anchor:end">{html.escape(sub)}</text>'
           f'<path d="M{M} {M + 6}H{PW - M}" stroke="#999" stroke-width=".25"/>'
           + body + '</svg>')
    with tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False, encoding="utf-8") as f:
        f.write(doc)
    subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(out), f.name], check=True)


# ── 내용 범위 찾기(래스터로 실제 그려진 곳만) ──────────────────────
class Ink:
    def __init__(self, svg, px=1600):
        self.vb = vbox(svg)
        self.k = px / self.vb[2]
        with tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False, encoding="utf-8") as f:
            f.write(svg)
        png = f.name + ".png"
        subprocess.run(["rsvg-convert", "-w", str(px), "-b", "white", "-o", png, f.name], check=True)
        self.a = np.array(Image.open(png).convert("L")) < 215

    def _ix(self, x0, y0, x1, y1):
        X0, Y0 = self.vb[0], self.vb[1]
        return (max(0, int((x0 - X0) * self.k)), max(0, int((y0 - Y0) * self.k)),
                int((x1 - X0) * self.k), int((y1 - Y0) * self.k))

    def bbox(self, x0, y0, x1, y1, pad=80):
        c0, r0, c1, r1 = self._ix(x0, y0, x1, y1)
        sub = self.a[r0:r1, c0:c1]
        rows, cols = np.where(sub.any(1))[0], np.where(sub.any(0))[0]
        if not len(rows):
            return None
        X0, Y0 = self.vb[0], self.vb[1]
        bx0 = X0 + (c0 + cols[0]) / self.k - pad; bx1 = X0 + (c0 + cols[-1]) / self.k + pad
        by0 = Y0 + (r0 + rows[0]) / self.k - pad; by1 = Y0 + (r0 + rows[-1]) / self.k + pad
        return (bx0, by0, bx1 - bx0, by1 - by0)

    def gap_rows(self, region):
        """region 안에서 아무것도 안 그려진 가로줄들(도면 y)."""
        x, y, w, h = region
        c0, r0, c1, r1 = self._ix(x, y, x + w, y + h)
        sub = self.a[r0:r1, c0:c1]
        empty = ~sub.any(1)
        return [self.vb[1] + (r0 + i) / self.k for i in np.where(empty)[0]]


def gap_runs(rows):
    """연속된 빈 줄 → (가운데, 두께)."""
    runs, st, prev = [], None, None
    for g in rows:
        if st is None or g - prev > 30:
            if st is not None: runs.append(((st + prev) / 2, prev - st))
            st = g
        prev = g
    if st is not None: runs.append(((st + prev) / 2, prev - st))
    return runs


def split_bands(ink, region, maxh):
    """위에서부터 maxh 이하 띠로 자름 — 경계는 (0.6~1)·maxh 구간에서 가장 넓은 빈 줄(문단 사이)."""
    x, y, w, h = region
    runs = gap_runs(ink.gap_rows(region))
    out, top, end = [], y, y + h
    while end - top > maxh:
        lo, hi = top + maxh * .6, top + maxh
        near = [r for r in runs if lo <= r[0] <= hi]
        if near:
            c = max(near, key=lambda r: (r[1], r[0]))[0]
        else:
            below = [r for r in runs if top + 50 < r[0] <= hi]
            c = below[-1][0] if below else hi
        out.append((x, top, w, c - top)); top = c
    out.append((x, top, w, end - top))
    return out


# ── 도면 종류별 쪽 만들기 ─────────────────────────────────────
AW, AH = PW - 2 * M, PH - 2 * M - TOP        # 도면 칸
Y0 = M + TOP


def strip_dims(svg):
    """도면 바깥 치수·축선 표시 빼기(1쪽을 더 크게) — 치수 묶음(L-dim)·축선 묶음(L-grid) 통째로."""
    for gid in ("L-dim", "L-grid"):
        i = svg.find(f'<g id="{gid}"')
        if i >= 0:
            svg = svg[:i] + svg[svg.index("</g>", i) + 4:]
    return svg


def plan_sheet(svg, tmp, tag, plan_box, panel_box, notes_box, tight=False):
    ink = Ink(svg)
    title = title_of(svg)
    pages = []
    # 1쪽: 도면만(글씨 크게) — tight면 바깥 치수·축선 빼고 벽·기호·글씨만 쪽 가득
    src1 = strip_dims(svg) if tight else svg
    pr = (Ink(src1).bbox(*plan_box, pad=100) if tight else ink.bbox(*plan_box, pad=150)) or plan_box
    pr = (pr[0] - 150, pr[1] - 150, pr[2] + 300, pr[3] + 300)   # 키운 글씨 들어갈 여유
    big = big_text(src1, pr, tag)
    p1 = pathlib.Path(tmp) / f"{tag}-1.pdf"
    page([nest(big, pr, M, Y0, AW, AH)], title, "1/2 · 도면 (목록·범례·주석은 2쪽)", p1)
    pages.append(p1)
    # 2쪽: 옆 목록·범례(2단) + 아래 주석
    parts = []
    nb = None
    if notes_box:   # 주석 시작 = 왼쪽 끝 띠(축선 동그라미 없는 곳)에 처음 글자가 나오는 줄
        lb = ink.bbox(notes_box[0], notes_box[1] - 600, notes_box[0] + 700, notes_box[3], pad=0)
        top = (lb[1] - 40) if lb else notes_box[1]
        nb = ink.bbox(notes_box[0], top, notes_box[2], notes_box[3], pad=40)
    pb = ink.bbox(*panel_box, pad=40)
    nh = 0
    if nb:
        k = AW / nb[2]; nh = min(nb[3] * k, 40)
        parts.append(nest(svg, nb, M, PH - M - nh, AW, nh))
        nh += 4
    if pb:
        ch0 = AH - nh
        best = None
        for n in (1, 2, 3):                      # 1~3단 중 글씨가 가장 크게 나오는 것
            cw0 = (AW - 6 * (n - 1)) / n
            bands = split_bands(ink, pb, max(pb[3] / n * 1.12, 300)) if n > 1 else [pb]
            if len(bands) > n:
                continue
            k = min(cw0 / pb[2], ch0 / max(b[3] for b in bands))
            if best is None or k > best[0] * 1.05:
                best = (k, bands)
        cols = best[1]
        cw = (AW - 6 * (len(cols) - 1)) / len(cols)
        ch = AH - nh
        for i, c in enumerate(cols):
            parts.append(nest(svg, c, M + i * (cw + 6), Y0, cw, ch))
    if not parts:                               # 옆 목록·주석이 없는 도면(L-00)은 1쪽만
        page([nest(big, pr, M, Y0, AW, AH)], title, "도면", p1)
        return pages
    p2 = pathlib.Path(tmp) / f"{tag}-2.pdf"
    page(parts, title, "2/2 · 목록·범례·주석", p2)
    pages.append(p2)
    return pages


def e04b_sheet(svg, tmp, tag):
    ink = Ink(svg)
    x, y, w, h = vbox(svg)
    title = title_of(svg)
    gaps = [g for g in ink.gap_rows((x, y, w, h)) if 1500 < g < 3500]
    cut = max(gaps) if gaps else 2500
    pr = ink.bbox(x, cut, x + w, y + h, pad=150)
    lg = ink.bbox(x, y, x + w, cut, pad=40)
    p1 = pathlib.Path(tmp) / f"{tag}-1.pdf"
    pr = (pr[0] - 150, pr[1] + 60, pr[2] + 300, pr[3] + 90)   # 위쪽은 범례와 붙어 있어 넓히지 않음
    page([nest(big_text(svg, pr, tag), pr, M, Y0, AW, AH)], title, "1/2 · 배선 평면 (범례·설명은 2쪽)", p1)
    p2 = pathlib.Path(tmp) / f"{tag}-2.pdf"
    page([nest(svg, lg, M, Y0, AW, AH)], title, "2/2 · 범례·설명", p2)
    return [p1, p2]


def e04_sheet(svg, tmp, tag):
    ink = Ink(svg, px=1800)
    x, y, w, h = vbox(svg)
    bb = ink.bbox(x, y, x + w, y + h, pad=10)
    title = title_of(svg)
    band = bb[2] * AH / AW                      # 쪽 가득 채우는 띠 높이
    bands = split_bands(ink, bb, band)
    out = []
    for i, b in enumerate(bands):
        p = pathlib.Path(tmp) / f"{tag}-{i}.pdf"
        page([nest(svg, b, M, Y0, AW, AH)], title, f"{i + 1}/{len(bands)}", p)
        out.append(p)
    return out


PLAN_BOX = (-2500, -2300, 13600, 12550)     # 평면·치수·축선(옆 목록 제외)
PANEL_BOX = (13700, -3300, 19600, 12450)    # 오른쪽 목록·범례
NOTES_BOX = (-3000, 12850, 19600, 14300)    # 위쪽 경계는 왼쪽 띠로 다시 찾음    # 아래 주석


def build(sheets, src_root, out_dir, sets):
    """sheets = [(출력 이름, svg 상대경로, 종류)], sets = {세트 이름: [출력 이름…]}"""
    out_dir.mkdir(parents=True, exist_ok=True)
    made = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, src, kind in sheets:
            svg = (src_root / src).read_text(encoding="utf-8")
            tag = src.replace("/", "_")
            if kind in ("plan", "plan-tight"):
                pages = plan_sheet(svg, tmp, tag, PLAN_BOX, PANEL_BOX, NOTES_BOX, tight=kind == "plan-tight")
            elif kind == "onepage":            # 도면 옆에 범례가 이미 배치된 도면 — 전체를 1쪽에
                one = pathlib.Path(tmp) / f"{tag}-1.pdf"
                page([nest(svg, vbox(svg), M, M + TOP, PW - 2 * M, PH - 2 * M - TOP)], title_of(svg) or "조명 위치도", "1쪽", one)
                pages = [one]
            elif kind == "e04b":
                pages = e04b_sheet(svg, tmp, tag)
            else:
                pages = e04_sheet(svg, tmp, tag)
            out = out_dir / name
            subprocess.run(["pdfunite", *map(str, pages), str(out)] if len(pages) > 1
                           else ["cp", str(pages[0]), str(out)], check=True)
            made[name] = out
    for setname, names in sets.items():
        subprocess.run(["pdfunite", *[str(made[n]) for n in names], str(out_dir / setname)], check=True)
    return made
