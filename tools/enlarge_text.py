#!/usr/bin/env python3
"""출력용 글씨 키우기 + 겹침 피하기 (2026-12-02)

A4 한 쪽에 도면을 넣으면 원래 글씨(36~90 단위)가 1mm 아래로 작아진다.
1쪽 도면만 대상으로, 크롬(playwright)에서 실제 글자 상자를 재서
  1) 같은 줄 묶음(같은 x·정렬·색, 줄 간격 가까움)과 그 뒤 말풍선 상자를 한 덩어리로 보고
  2) 덩어리마다 기준점(글씨 x, 묶음 가운데 y)을 중심으로 확대 — 가장 작은 글씨가 min_units 이상
  3) 큰 글씨(방 이름 등)부터 자리 잡고, 겹치는 덩어리는 가까운 빈 곳으로 옮김(멀리 옮기면 회색 지시선)
  4) 끝까지 못 피한 겹침은 목록으로 돌려줌(사람이 확인)
원본 SVG 좌표계(mm 단위 도면 좌표) 그대로 돌려준다.
"""
import json
from playwright.sync_api import sync_playwright

JS = r"""
([minU, kMin, kMax, bounds]) => {
  const svg = document.querySelector('svg');
  const root = svg.getScreenCTM().inverse();
  const toUser = (r) => {           // client rect -> root user box
    const p1 = svg.createSVGPoint(); p1.x = r.left; p1.y = r.top;
    const p2 = svg.createSVGPoint(); p2.x = r.right; p2.y = r.bottom;
    const a = p1.matrixTransform(root), b = p2.matrixTransform(root);
    return {x0: Math.min(a.x, b.x), y0: Math.min(a.y, b.y), x1: Math.max(a.x, b.x), y1: Math.max(a.y, b.y)};
  };
  const plain = (el) => true;        // 부모 변환은 아래에서 행렬로 처리
  const rootInv = DOMMatrix.fromMatrix(svg.getScreenCTM()).inverse();
  const parentM = (el) => rootInv.multiply(DOMMatrix.fromMatrix(el.parentNode.getScreenCTM()));   // 부모 좌표 → 도면 좌표
  const texts = [...svg.querySelectorAll('text')].filter(t => t.textContent.trim() && plain(t)
      && !t.closest('defs') && getComputedStyle(t).display !== 'none');
  const info = texts.map(t => {
    const cs = getComputedStyle(t);
    const b = toUser(t.getBoundingClientRect());
    return {t, fs: parseFloat(cs.fontSize), anchor: cs.textAnchor,
            fill: cs.fill, x: parseFloat(t.getAttribute('x') || 0), y: parseFloat(t.getAttribute('y') || 0),
            rot: (t.getAttribute('transform') || '').includes('rotate'), b};
  }).filter(i => i.b.x1 > i.b.x0 && i.b.x0 >= bounds[0] - 50 && i.b.x1 <= bounds[2] + 50
                 && i.b.y0 >= bounds[1] - 50 && i.b.y1 <= bounds[3] + 50);
  // 1) 줄 묶음
  const used = new Set(); const units = [];
  const order = info.slice().sort((a, b) => a.y - b.y);
  for (const i of order) {
    if (used.has(i)) continue;
    const blk = [i]; used.add(i); let last = i;
    for (const j of order) {
      if (used.has(j) || j.rot || i.rot) continue;
      if (Math.abs(j.x - i.x) < 6 && j.anchor === i.anchor && j.fill === i.fill && j.y > last.y && j.y - last.y < Math.max(last.fs, j.fs) * 1.45 && Math.max(j.fs, last.fs) / Math.min(j.fs, last.fs) < 1.5 && Math.abs(j.b.y0 - last.b.y1) < Math.max(last.fs, j.fs) * 0.8) {
        blk.push(j); used.add(j); last = j;
      }
    }
    units.push({items: blk});
  }
  // 말풍선(rect·path) — 묶음을 감싸는 작은 도형
  const shapes = [...svg.querySelectorAll('rect,path')].filter(s => plain(s) && !s.closest('defs')).map(s => {
    const b = toUser(s.getBoundingClientRect()); return {s, b, area: (b.x1 - b.x0) * (b.y1 - b.y0)};
  });
  for (const u of units) {
    const bb = {x0: Math.min(...u.items.map(i => i.b.x0)), y0: Math.min(...u.items.map(i => i.b.y0)),
                x1: Math.max(...u.items.map(i => i.b.x1)), y1: Math.max(...u.items.map(i => i.b.y1))};
    u.b = bb;
    const ua = (bb.x1 - bb.x0) * (bb.y1 - bb.y0);
    u.shapes = shapes.filter(s => s.b.x0 <= bb.x0 + 5 && s.b.y0 <= bb.y0 + 5 && s.b.x1 >= bb.x1 - 5 && s.b.y1 >= bb.y1 - 5
                                && s.area < ua * 3.2 && s.area > 0 && (s.b.x1 - s.b.x0) < (bb.x1 - bb.x0) + 600);
    if (u.shapes.length) {
      for (const s of u.shapes) { bb.x0 = Math.min(bb.x0, s.b.x0); bb.y0 = Math.min(bb.y0, s.b.y0); bb.x1 = Math.max(bb.x1, s.b.x1); bb.y1 = Math.max(bb.y1, s.b.y1); }
    }
    u.fs = Math.min(...u.items.map(i => i.fs));
    // 줄 간격이 좁아 원래부터 붙은 묶음(말풍선 제목·첫 줄 등) → 줄마다 아래로 조금씩 벌림
    let acc = 0; u.items[0].ex = 0;
    for (let n = 1; n < u.items.length; n++) {
      const a = u.items[n - 1], c = u.items[n];
      const need = a.fs * 0.28 + c.fs * 0.92, gap = c.y - a.y;
      if (gap < need) acc += need - gap;
      c.ex = acc;
    }
    u.extra = acc; u.top = bb.y0;
    bb.y1 += acc;
    const m = (u.items[0].fill.match(/\d+/g) || [0, 0, 0]).map(Number);
    u.minor = Math.max(...m) - Math.min(...m) < 18 && Math.min(...m) > 80
      && !u.items.some(i => ['room', 'room-a', 'tag'].some(c => i.t.classList.contains(c)) || i.t.closest('g[data-dev],g[data-outlet],g[data-sensor]'));   // 회색 보조 글씨(가구 치수 등)
    u.big = Math.max(...u.items.map(i => i.fs));
    const f = u.items[0];
    u.ax = f.anchor === 'middle' ? (bb.x0 + bb.x1) / 2 : f.anchor === 'end' ? bb.x1 : bb.x0;
    u.ay = (bb.y0 + bb.y1) / 2;
    u.k = Math.min(kMax, Math.max(kMin, minU / u.fs), Math.max(kMin, minU * 1.5 / u.big));
  }
  // 2) 확대 후 상자
  const sc = (u, dx, dy) => ({x0: u.ax + (u.b.x0 - u.ax) * u.k + dx, x1: u.ax + (u.b.x1 - u.ax) * u.k + dx,
                              y0: u.ay + (u.b.y0 - u.ay) * u.k + dy, y1: u.ay + (u.b.y1 - u.ay) * u.k + dy});
  const hit = (a, b, m) => a.x0 < b.x1 + m && b.x0 < a.x1 + m && a.y0 < b.y1 + m && b.y0 < a.y1 + m;
  const inside = (a) => a.x0 >= bounds[0] && a.x1 <= bounds[2] && a.y0 >= bounds[1] && a.y1 <= bounds[3];
  units.sort((a, b) => (a.minor - b.minor) || (b.shapes.length > 0) - (a.shapes.length > 0) || b.big - a.big || (b.b.x1 - b.b.x0) - (a.b.x1 - a.b.x0));
  const placed = []; const conflicts = []; const leaders = []; const hidden = [];
  const inUnit = new Set(); units.forEach(u => u.shapes.forEach(s => inUnit.add(s.s)));
  for (const c of svg.querySelectorAll('circle, rect, g[data-outlet], g[data-dev]')) {          // 콘센트·센서 같은 작은 기호는 가리지 않게
    if (inUnit.has(c) || c.closest('#L-grid')) continue;
    const b = toUser(c.getBoundingClientRect());
    if (b.x1 - b.x0 < 320 && b.y1 - b.y0 < 320 && b.x1 > b.x0) placed.push(b);
  }
  for (const u of units) {
    const base = sc(u, 0, 0); const h = base.y1 - base.y0, w = base.x1 - base.x0;
    let best = null;
    const free = (bx) => inside(bx) && !placed.some(p => hit(bx, p, 12));
    if (free(base)) best = [0, 0];
    else if (!u.items.some(i => i.rot)) {
      const step = Math.max(40, h * 0.35);
      search: for (let r = 1; r <= (u.minor ? 4 : 22); r++) {
        const d = r * step;
        const cands = [[0, -d], [0, d], [d, 0], [-d, 0], [d * .7, -d * .7], [-d * .7, -d * .7], [d * .7, d * .7], [-d * .7, d * .7]];
        for (const [dx, dy] of cands) { if (free(sc(u, dx, dy))) { best = [dx, dy]; break search; } }
      }
    }
    let fin = best || [0, 0];
    if (!best && u.minor) {           // 회색 보조 글씨는 자리 없으면 1쪽에서 숨김(사이트 원본엔 그대로)
      hidden.push(u.items.map(i => i.t.textContent).join(' / ').slice(0, 40));
      for (const el of [...u.items.map(i => i.t), ...u.shapes.map(s => s.s)]) el.setAttribute('display', 'none');
      continue;
    }
    if (!best) conflicts.push(u.items.map(i => i.t.textContent).join(' / ').slice(0, 60));
    const bx = sc(u, fin[0], fin[1]); placed.push(bx);
    const T = new DOMMatrix().translate(fin[0] + u.ax, fin[1] + u.ay).scale(u.k).translate(-u.ax, -u.ay);
    const H = Math.max(1, (u.b.y1 - u.extra) - u.top);
    const pre = new Map();
    u.items.forEach(i => pre.set(i.t, new DOMMatrix().translate(0, i.ex || 0)));
    u.shapes.forEach(sh => pre.set(sh.s, new DOMMatrix().translate(0, u.top).scale(1, (H + u.extra) / H).translate(0, -u.top)));
    for (const el of [...u.items.map(i => i.t), ...u.shapes.map(s => s.s)]) {
      const P = parentM(el); const M = P.inverse().multiply(T).multiply(pre.get(el)).multiply(P);
      el.setAttribute('transform', `matrix(${[M.a, M.b, M.c, M.d, M.e, M.f].map(v => +v.toFixed(4)).join(' ')}) ` + (el.getAttribute('transform') || ''));
    }
    const dist = Math.hypot(fin[0], fin[1]);
    if (dist > Math.min(h * 0.5, 160)) {                 // 원래 자리 → 옮긴 상자 가장 가까운 점
      const ox = u.ax, oy = u.ay;
      const px = Math.max(bx.x0, Math.min(ox, bx.x1)), py = Math.max(bx.y0, Math.min(oy, bx.y1));
      leaders.push([ox, oy, px, py]);
    }
  }
  if (leaders.length) {
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    g.setAttribute('id', 'print-leaders');
    for (const [a, b, c, d] of leaders) {
      const l = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      l.setAttribute('d', `M${a.toFixed(0)} ${b.toFixed(0)}L${c.toFixed(0)} ${d.toFixed(0)}`);
      l.setAttribute('stroke', '#666'); l.setAttribute('stroke-width', '14'); l.setAttribute('stroke-dasharray', '30 20'); l.setAttribute('fill', 'none');
      g.appendChild(l);
    }
    svg.appendChild(g);
  }
  return {svg: svg.outerHTML, n: units.length, moved: leaders.length, conflicts, hidden};
}
"""


def enlarge(svg_text, region, min_units, k_min=1.15, k_max=3.2, px=2400):
    """region = (x, y, w, h) 도면 좌표 — 이 안의 글씨만 다룸, 옮길 때도 이 안에서."""
    x, y, w, h = region
    bounds = [x, y, x + w, y + h]
    html = "<!doctype html><html><body style='margin:0'>" + svg_text + "</body></html>"
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": px, "height": int(px * h / w) + 10})
        pg.set_content(html)
        pg.evaluate("""([x,y,w,h,px]) => { const s=document.querySelector('svg');
            s.setAttribute('viewBox', `${x} ${y} ${w} ${h}`); s.setAttribute('width', px); s.setAttribute('height', Math.round(px*h/w)); }""",
                    [x, y, w, h, px])
        r = pg.evaluate(JS, [min_units, k_min, k_max, bounds])
        b.close()
    return r
