#!/usr/bin/env python3
"""도면 출력용 PDF 생성 — A4 가로, 도면은 쪽 가득(목록·범례·주석은 다음 쪽), 도면 글씨 조금 크게.

사용: python3 tools/make_print.py   (저장소 루트에서)
결과: assets/print/*.pdf  — 도면별 PDF + 조명 배선 세트 + 전체 세트 (쪽 나누기 규칙은 tools/print_a4.py)
"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import print_a4 as P

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHEETS = [
    ("A-00_기준평면도.pdf", "plan-v2.svg", "plan"),
    ("E-02_전원콘센트.pdf", "power/plan-power-e02.svg", "plan-tight"),
    ("E-03_네트워크.pdf", "power/plan-net-e03.svg", "plan-tight"),
    ("조명위치도.pdf", "iot/plan-lighting-pos.svg", "onepage"),
    ("E-04-2_조명배선평면도.pdf", "iot/plan-wiring-plan-e04b.svg", "e04b"),
    ("E-04_조명배선계통도.pdf", "iot/plan-wiring-e04.svg", "e04"),
]
SETS = {"조명배선도_세트.pdf": ["조명위치도.pdf", "E-04-2_조명배선평면도.pdf", "E-04_조명배선계통도.pdf"],
        "도면_전체.pdf": [s[0] for s in SHEETS]}

if __name__ == "__main__":
    made = P.build(SHEETS, ROOT / "assets", ROOT / "assets/print", SETS)
    print("ok:", *made, *SETS)
