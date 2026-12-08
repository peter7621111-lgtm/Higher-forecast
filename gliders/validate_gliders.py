#!/usr/bin/env python3
"""gliders.json 검사 (CI용). 앱(core-glider CatalogValidator)과 같은 규칙 + 사람이 고칠 때 자주 틀리는 것.

문제가 하나라도 있으면 종료 코드 1 — PR 합치기 전에 고쳐야 한다. 앱도 같은 검사를 한 번 더 한다(이중 검증).
사용: python validate_gliders.py gliders.json [이전판.json]
  이전판을 주면 version이 올라갔는지, 지워진 기체가 있는지도 본다.
"""
import json
import re
import sys

SUPPORTED_SCHEMA = 1
SINK_MIN, SINK_MAX = 0.8, 1.8          # 선회 침하율 정상 범위 (m/s)
GRADES = {"EN_A", "EN_B", "EN_C", "EN_D", "CCC", "TANDEM", "MINIWING", "UNKNOWN",  # UNKNOWN = 미분류(예: 등급 없는 단일 표피 Davinci Tune)
          "EN-A", "EN-B", "EN-C", "EN-D"}
SINK_SOURCES = {"OFFICIAL", "ESTIMATED_BY_GRADE_SPEED", "ESTIMATED_GRADE_ONLY", "USER"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9.-]*$")


def problems(cat, prev=None):
    p = []
    if not isinstance(cat, dict):
        return ["맨 바깥이 객체({...})가 아님"]
    if cat.get("schemaVersion") != SUPPORTED_SCHEMA:
        p.append(f"schemaVersion은 {SUPPORTED_SCHEMA}이어야 함: {cat.get('schemaVersion')}")
    ver = str(cat.get("version", ""))
    if not re.fullmatch(r"\d{4}\.\d{2}\.\d{2}-\d+", ver):
        p.append(f"version 형식(YYYY.MM.DD-번호) 아님: {ver!r}")
    gl = cat.get("gliders")
    if not isinstance(gl, list) or not gl:
        return p + ["gliders 목록이 비어 있음"]
    ids, size_ids = set(), set()
    for g in gl:
        gid = g.get("id", "?")
        for k in ("id", "brand", "model", "sizes"):
            if not g.get(k):
                p.append(f"{gid}: {k} 없음")
        if gid in ids:
            p.append(f"중복 id: {gid}")
        ids.add(gid)
        if not ID_RE.match(str(gid)):
            p.append(f"{gid}: id는 소문자·숫자·-·. 만 (예: ozone-rush-6)")
        for s in g.get("sizes") or []:
            sid = s.get("sizeId", "?")
            where = f"{gid}/{sid}"
            if sid in size_ids:
                p.append(f"중복 sizeId: {where}")
            size_ids.add(sid)
            if not s.get("label"):
                p.append(f"{where}: label 없음")
            if s.get("grade") not in GRADES:
                p.append(f"{where}: grade 값 모름 {s.get('grade')!r} (EN_A~EN_D, CCC, TANDEM, MINIWING, UNKNOWN)")
            if s.get("sinkSource", "ESTIMATED_GRADE_ONLY") not in SINK_SOURCES:
                p.append(f"{where}: sinkSource 값 모름 {s.get('sinkSource')!r}")
            sink = s.get("thermalingSinkMs")
            if not isinstance(sink, (int, float)) or not (SINK_MIN <= sink <= SINK_MAX):
                p.append(f"{where}: 선회 침하율 {sink} 이 범위({SINK_MIN}~{SINK_MAX}) 밖")
            lo, hi = s.get("weightMinKg"), s.get("weightMaxKg")
            if not all(isinstance(v, (int, float)) for v in (lo, hi)) or not (0 < lo < hi):
                p.append(f"{where}: 체중 범위 이상 {lo}~{hi}")
            elif not (30 <= lo and hi <= 300):
                p.append(f"{where}: 체중 범위가 비현실적 {lo}~{hi} kg")
            for k, rng in (("trimSpeedKmh", (25, 60)), ("glideRatio", (5, 15)), ("minSinkMs", (0.7, 1.6)), ("flatAreaM2", (10, 50))):
                v = s.get(k)
                if v is not None and not (isinstance(v, (int, float)) and rng[0] <= v <= rng[1]):
                    p.append(f"{where}: {k} {v} 이 범위({rng[0]}~{rng[1]}) 밖")
    if prev is not None:
        pv = str(prev.get("version", ""))
        if ver <= pv:
            p.append(f"version을 올려야 함: 이전 {pv} → 지금 {ver}")
        gone = {g.get("id") for g in prev.get("gliders", [])} - ids
        if gone:
            p.append(f"지워진 기체 {len(gone)}개 (지우지 말고 deprecated: true로): {sorted(gone)[:10]}")
    return p


def main(argv):
    if len(argv) < 2:
        print(__doc__); return 2
    try:
        cat = json.load(open(argv[1], encoding="utf-8"))
    except Exception as e:
        print(f"JSON을 읽지 못함: {e}"); return 1
    prev = None
    if len(argv) > 2:
        try:
            prev = json.load(open(argv[2], encoding="utf-8"))
        except Exception:
            prev = None  # 이전판이 없으면(처음) 비교하지 않음
    p = problems(cat, prev)
    n = sum(len(g.get("sizes") or []) for g in cat.get("gliders") or []) if isinstance(cat, dict) else 0
    if p:
        print(f"문제 {len(p)}건 — 고친 뒤 다시 올려 주세요:")
        for x in p:
            print(" -", x)
        return 1
    print(f"통과: {cat['version']} · 기체 {len(cat['gliders'])}개 · 사이즈 {n}개")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
