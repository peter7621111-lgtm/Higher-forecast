"""
전국 오프라인 지도 만들기 (하이어 앱, docs/04 8절 권장안).

1) 벡터 지도: Protomaps 일일 빌드(OpenStreetMap, ODbL)에서 한국 범위 z0~14 타일만 범위 요청으로 잘라 vector_kr.pmtiles
2) 지형 음영: AWS Terrain Tiles(Terrarium PNG) 한국 범위 z0~10을 묶어 dem_kr.pmtiles
3) map_manifest.json: 파일 크기·SHA-256·만든 날 (앱이 받기 전에 남은 공간을 확인하고, 받은 뒤 검증)

잘라 낸 타일은 원본과 같은 바이트다(다시 압축하지 않음). 사용: python build_map.py --out <폴더> [--build 20261202]
"""
import argparse, datetime, gzip, hashlib, io, json, math, os, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

from pmtiles.tile import (Compression, TileType, deserialize_directory, deserialize_header, find_tile, zxy_to_tileid)
from pmtiles.writer import Writer

BOX = (124.0, 32.8, 131.2, 38.9)          # 서·남·동·북 (남한 + 제주·울릉·독도 여유)
DEM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
UA = {"User-Agent": "higher-map-builder"}
POOL = ThreadPoolExecutor(16)


def get(url, start=None, length=None, tries=5):
    h = dict(UA)
    if start is not None: h["Range"] = f"bytes={start}-{start + length - 1}"
    for k in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=120).read()
        except Exception as e:
            err = e; time.sleep(2 + 3 * k)
    raise err


def tiles_in_box(z):
    n = 2 ** z
    def tx(lon): return min(n - 1, int((lon + 180) / 360 * n))
    def ty(lat):
        r = math.radians(lat); return min(n - 1, int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * n))
    w, s, e, nn = BOX
    for x in range(tx(w), tx(e) + 1):
        for y in range(ty(nn), ty(s) + 1):
            yield x, y


def header_box(min_z, max_z, ttype, comp):
    w, s, e, n = BOX
    return {"tile_type": ttype, "tile_compression": comp, "min_zoom": min_z, "max_zoom": max_z,
            "min_lon_e7": int(w * 1e7), "min_lat_e7": int(s * 1e7), "max_lon_e7": int(e * 1e7), "max_lat_e7": int(n * 1e7),
            "center_zoom": 8, "center_lon_e7": int(127.8 * 1e7), "center_lat_e7": int(36.3 * 1e7)}


def build_vector(out_path, build, max_z=14):
    src = f"https://build.protomaps.com/{build}.pmtiles"
    head = get(src, 0, 16384)
    h = deserialize_header(head[:127])
    def decomp(b): return gzip.decompress(b) if h["internal_compression"] == Compression.GZIP else b
    root = deserialize_directory(head[h["root_offset"]:h["root_offset"] + h["root_length"]])   # 압축 풀기는 함수가 한다
    meta = json.loads(decomp(get(src, h["metadata_offset"], h["metadata_length"])))

    wanted = sorted(zxy_to_tileid(z, x, y) for z in range(0, max_z + 1) for x, y in tiles_in_box(z))
    print(f"벡터: 원하는 타일 {len(wanted):,}개 (z0~{max_z})")

    # 잎 디렉터리: 원하는 타일 범위와 겹치는 것만 받는다(여러 단계도 처리)
    leaf_cache = {}
    def fetch_leaf(off, ln): return deserialize_directory(get(src, h["leaf_directory_offset"] + off, ln))

    def resolve(ids, directory):
        """ids → {tileid: (offset, length)}; 디렉터리가 잎을 가리키면 내려간다."""
        out = {}; need = {}
        for tid in ids:
            e = find_tile(directory, tid)
            if e is None: continue
            if e.run_length == 0: need.setdefault((e.offset, e.length), []).append(tid)
            else: out[tid] = (e.offset, e.length)
        keys = [k for k in need if k not in leaf_cache]
        for k, d in zip(keys, POOL.map(lambda k: fetch_leaf(*k), keys)): leaf_cache[k] = d
        for k, sub in need.items(): out.update(resolve(sub, leaf_cache[k]))
        return out

    entries = resolve(wanted, root)
    print(f"벡터: 위치 찾음 {len(entries):,}개, 잎 디렉터리 {len(leaf_cache)}개")

    # 자료 범위를 묶어 받는다 (가까운 범위는 한 요청으로)
    spans = sorted(set(entries.values()))
    groups = []; cur = None
    for off, ln in spans:
        if cur and off - (cur[0] + cur[1]) < 65536 and (off + ln) - cur[0] < 8 << 20: cur[1] = max(cur[1], off + ln - cur[0]); cur[2].append((off, ln))
        else:
            cur = [off, ln, [(off, ln)]]; groups.append(cur)
    print(f"벡터: 받을 범위 {len(groups):,}묶음, 약 {sum(g[1] for g in groups) / 1e6:.0f}MB")
    data = {}
    def fetch_group(g):
        blob = get(src, h["tile_data_offset"] + g[0], g[1])
        return {(o, l): blob[o - g[0]:o - g[0] + l] for o, l in g[2]}
    done = 0
    for part in POOL.map(fetch_group, groups):
        data.update(part); done += 1
        if done % 200 == 0: print(f"  {done}/{len(groups)}")

    with open(out_path, "wb") as f:
        wr = Writer(f)
        for tid in wanted:
            if tid in entries: wr.write_tile(tid, data[entries[tid]])
        hdr = header_box(0, max_z, h["tile_type"], h["tile_compression"])
        meta["attribution"] = meta.get("attribution") or "© OpenStreetMap contributors, Protomaps"
        wr.finalize(hdr, meta)
    print(f"벡터 완료: {os.path.getsize(out_path) / 1e6:.0f}MB")


def build_dem(out_path, max_z=10):
    jobs = [(z, x, y) for z in range(0, max_z + 1) for x, y in tiles_in_box(z)]
    print(f"지형: 타일 {len(jobs):,}개 (z0~{max_z})")
    pngs = dict(zip(jobs, POOL.map(lambda j: get(DEM.format(z=j[0], x=j[1], y=j[2])), jobs)))
    with open(out_path, "wb") as f:
        wr = Writer(f)
        for tid, j in sorted((zxy_to_tileid(*j), j) for j in jobs): wr.write_tile(tid, pngs[j])
        wr.finalize(header_box(0, max_z, TileType.PNG, Compression.NONE),
                    {"attribution": "SRTM and GMTED2010 terrain data courtesy of the U.S. Geological Survey; ETOPO1: NOAA",
                     "encoding": "terrarium"})
    print(f"지형 완료: {os.path.getsize(out_path) / 1e6:.0f}MB")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--build", default=(datetime.date.today() - datetime.timedelta(days=1)).strftime("%Y%m%d"))
    ap.add_argument("--skip-vector", action="store_true")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    v = os.path.join(a.out, "vector_kr.pmtiles"); d = os.path.join(a.out, "dem_kr.pmtiles")
    if not a.skip_vector: build_vector(v, a.build)
    build_dem(d)
    man = {"schema": 1, "created": int(time.time()), "protomaps_build": a.build, "box": BOX,
           "files": {n: {"bytes": os.path.getsize(p), "sha256": sha(p)} for n, p in (("vector_kr.pmtiles", v), ("dem_kr.pmtiles", d)) if os.path.exists(p)},
           "attribution": ["© OpenStreetMap contributors (ODbL), Protomaps",
                           "SRTM and GMTED2010 terrain data courtesy of the U.S. Geological Survey; ETOPO1: NOAA"]}
    json.dump(man, open(os.path.join(a.out, "map_manifest.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(man["files"]))
