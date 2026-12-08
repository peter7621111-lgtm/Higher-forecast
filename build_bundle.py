"""
한반도 예보 묶음 만들기 (2단계 E 방식 "공장", docs/14).

Open-Meteo 공개 데이터(AWS s3://openmeteo, CC-BY 4.0)를 읽어, 지금 앱이 API에서 받는 것과 같은 모양의
지점 응답(JSON)을 1°×1° 타일로 만든다. 앱은 내 주변 타일만 받아 그대로 PointForecast.parse 한다.

API와 같은 값이 나오게 하는 처리 (docs/14 3절에서 실측으로 확인):
  - 저장소: API와 같은 시계열 저장소 data/<모델>/<변수>/chunk_<n>.om (GFS 1시간, ECMWF 3시간)
  - 2m 기온: 원자료 + 0.0065 × (gfs013 칸 평균 고도 − 지점 고도)
  - 일사(전체·산란): 시계열 저장소(data/)에서는 API의 t시 = 원자료 t시 (발표별 data_run은 한 시간 밀려 있어 쓰지 않음).
    직달 = 전체 − 산란
  - 이슬점: Magnus(17.625, 243.04), 지표 기압: 기압고도식(해면기압, 보정 기온, 지점 고도)
  - 바람: u·v → 풍속·풍향 (풍향 = 불어오는 쪽)
  - ECMWF: 3시간 → 1시간 곡선(Catmull-Rom 계열 Hermite) 보간
  - 지점 고도: copernicus_dem90 (API와 같은 지형), GFS 지표값은 gfs013 가장 가까운 칸.
    단 그 칸이 바다(칸 고도 −999)면 주변 3×3 중 가장 가까운 육지 칸 (API 선택과 112곳 중 106곳 일치, 나머지는 해안 바다 지점만 — docs/14).
    바다 칸은 고도 보정을 하지 않는다(API도 원자료 그대로).

사용: python build_bundle.py --out <폴더> [--hours-back 3 --hours-ahead 60] [--lat 32 40 --lon 123 133]
"""
import argparse, gzip, hashlib, json, math, os, time
import numpy as np
import omfiles, s3fs

BUCKET = "openmeteo"
GFS_LEVELS = [1000, 975, 950, 925, 900, 850, 800, 750, 700, 600, 500, 400, 300]   # 앱 PressureLevels.GFS
ECMWF_LEVELS = [1000, 925, 850, 700, 600, 500]                                     # 앱 ForecastModel.ECMWF

fs = s3fs.S3FileSystem(anon=True, default_block_size=16 * 1024)
POOL = __import__("concurrent.futures").futures.ThreadPoolExecutor(16)   # 변수 여러 개를 동시에 받는다
_meta = {}


def meta(model):
    if model not in _meta:
        _meta[model] = json.loads(fs.cat_file(f"{BUCKET}/data/{model}/static/meta.json"))
    return _meta[model]


class Grid:
    """규칙 격자(0.25°) 또는 gfs013(약 0.117°, 위도는 거의 등간격인 가우스 격자)."""
    def __init__(self, ny, nx, lat0, lat1):
        self.ny, self.nx, self.lat0, self.dlat = ny, nx, lat0, (lat1 - lat0) / (ny - 1)
        self.dlon = 360.0 / nx

    def ij(self, lat, lon):
        return int(round((lat - self.lat0) / self.dlat)), int(round((lon + 180) / self.dlon)) % self.nx

    def latlon(self, i, j):
        return self.lat0 + i * self.dlat, -180 + j * self.dlon


G025 = Grid(721, 1440, -90.0, 90.0)
G013 = Grid(1536, 3072, -89.912125, 89.912125)


def read_series(model, var, grid, i0, i1, j0, j1, h0, h1):
    """[i0,i1)×[j0,j1) 칸의 시각 [h0,h1) 값 (h = 모델 간격 단위 번호). 조각(chunk) 경계를 이어 붙인다."""
    m = meta(model); ct = m["chunk_time_length"]
    parts = []
    for c in range(h0 // ct, (h1 - 1) // ct + 1):
        a = max(h0, c * ct) - c * ct; b = min(h1, (c + 1) * ct) - c * ct
        path = f"{BUCKET}/data/{model}/{var}/chunk_{c}.om"
        parts.append(retry(lambda: omfiles.OmFileReader.from_fsspec(fs, path).read_array((slice(i0, i1), slice(j0, j1), slice(a, b))), path))
    return np.concatenate(parts, axis=2)


def retry(fn, what, tries=4):
    """원본이 갱신되는 중에 읽으면 'Corrupted data'가 난다(2026-12-04·06 실패 2건). 캐시를 비우고 기다렸다 다시 읽는다."""
    for k in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if k == tries - 1:
                raise
            wait = 20 * (k + 1)
            print(f"다시 시도 {k + 1}/{tries - 1} ({wait}초 뒤): {what} — {e}", flush=True)
            fs.invalidate_cache()
            time.sleep(wait)


def read_static(model, grid, i0, i1, j0, j1):
    path = f"{BUCKET}/data/{model}/static/HSURF.om"
    return retry(lambda: omfiles.OmFileReader.from_fsspec(fs, path).read_array((slice(i0, i1), slice(j0, j1))), path)


_dem = {}


def dem90(lat, lon):
    """지점 고도 (copernicus_dem90, 3초 간격). 위도 1° 파일별로 읽는다(파일은 한 번만 연다)."""
    L = math.floor(lat)
    if L not in _dem: _dem[L] = omfiles.OmFileReader.from_fsspec(fs, f"{BUCKET}/data/copernicus_dem90/static/lat_{L}.om")
    r = _dem[L]
    row = min(int(round((lat - L) * 1200)), r.shape[0] - 1); col = int(round((lon + 180) * 1200)) % r.shape[1]
    v = float(r.read_array((slice(row, row + 1), slice(col, col + 1)))[0, 0])
    return 0.0 if math.isnan(v) else v


def land_cell(grid, hs, off_i, off_j, i, j, lat, lon, elev=None):
    """API 칸 선택 근사 (docs/14 3번): 가장 가까운 칸이 바다(칸 고도 −999)면 주변 3×3 중 가장 가까운 육지 칸.
    해안 112곳 중 106곳이 API와 같은 칸, 다른 곳은 해안 바다 지점뿐. hs는 [off_i.., off_j..] 영역의 칸 고도."""
    if hs[i - off_i, j - off_j] > -999: return i, j
    best = None
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if hs[i + di - off_i, j + dj - off_j] <= -999: continue
            if elev is not None and di != 0 and dj != 0: continue   # ECMWF: 상하좌우만 (대각선 육지만 있으면 바다 칸 유지 — API와 일치)
            cl, cn = grid.latlon(i + di, j + dj); dist = math.hypot(lat - cl, (lon - cn) * math.cos(math.radians(lat)))
            # elev가 있으면 지점 고도와 가장 비슷한 육지 칸 (ECMWF에서 API와 일치), 없으면 가장 가까운 육지 칸 (GFS)
            key = (abs(float(hs[i + di - off_i, j + dj - off_j]) - elev), dist) if elev is not None else (dist,)
            if best is None or key < best[0]: best = (key, i + di, j + dj)
    return (best[1], best[2]) if best else (i, j)


def speed_dir(u, v):
    return np.hypot(u, v), (np.degrees(np.arctan2(-u, -v)) + 360.0) % 360.0


def hermite_hourly(x3, t3, t1):
    """3시간 간격 값 x3(…, n)을 1시간 시각 t1에 Catmull-Rom 계열 Hermite로 보간 (끝은 끝값 복제)."""
    out = np.empty(x3.shape[:-1] + (len(t1),), dtype=np.float64)
    step = t3[1] - t3[0]
    for k, t in enumerate(t1):
        p = (t - t3[0]) / step; i1 = int(math.floor(p)); f = p - i1
        idx = [min(max(i, 0), len(t3) - 1) for i in (i1 - 1, i1, i1 + 1, i1 + 2)]
        A, B, C, D = (x3[..., i] for i in idx)
        a = -A / 2 + 3 * B / 2 - 3 * C / 2 + D / 2; b = A - 5 * B / 2 + 2 * C - D / 2; c = -A / 2 + C / 2
        out[..., k] = ((a * f + b) * f + c) * f + B
    return out


def rnd(x, d):
    return [None if (v is None or (isinstance(v, float) and math.isnan(v))) else round(float(v), d) for v in x]


def build(out, lat_range, lon_range, hours_back, hours_ahead, flat=False):
    t_start = time.time()
    now_h = int(time.time() // 3600)
    H0, H1 = now_h - hours_back, now_h + hours_ahead + 1           # 1시간 단위 [H0, H1)
    times = [h * 3600 for h in range(H0, H1)]
    la0, la1 = lat_range; lo0, lo1 = lon_range
    points = [(la0 + 0.25 * a, lo0 + 0.25 * b) for a in range(int((la1 - la0) * 4)) for b in range(int((lo1 - lo0) * 4))]

    # ── 0.25° 박스 (GFS 층·CAPE·해면기압, ECMWF) ──
    i0, j0 = G025.ij(la0, lo0); i1, j1 = G025.ij(la1, lo1)
    i0 -= 1; j0 -= 1; i1 += 1; j1 += 1                      # 해안 칸 선택(주변 3×3)용 여유
    hs_gfs025 = read_static("ncep_gfs025", G025, i0, i1, j0, j1)
    hs_ec = read_static("ecmwf_ifs025", G025, i0, i1, j0, j1)
    names = [f"{v}_{p}hPa" for p in GFS_LEVELS for v in ("temperature", "relative_humidity", "geopotential_height", "wind_u_component", "wind_v_component")] + ["cape", "pressure_msl"]
    gfs025 = dict(zip(names, POOL.map(lambda v: read_series("ncep_gfs025", v, G025, i0, i1, j0, j1, H0, H1), names)))
    print(f"GFS 0.25° {len(gfs025)}개 변수 {time.time() - t_start:.0f}초")

    # ECMWF: 3시간 단위 번호로 앞뒤 여유를 두고 읽은 뒤 1시간으로 곡선 보간
    E0, E1 = (H0 // 3) - 1, (H1 // 3) + 2
    t3 = np.array([e * 10800 for e in range(E0, E1)], dtype=np.float64)
    names = [f"{v}_{p}hPa" for p in ECMWF_LEVELS for v in ("geopotential_height", "wind_u_component", "wind_v_component")] + ["wind_u_component_10m", "wind_v_component_10m"]
    ec = dict(zip(names, POOL.map(lambda v: hermite_hourly(read_series("ecmwf_ifs025", v, G025, i0, i1, j0, j1, E0, E1).astype(np.float64), t3, times), names)))
    print(f"ECMWF {len(ec)}개 변수 {time.time() - t_start:.0f}초")

    # ── gfs013 박스 (지표) ──
    k0, m0 = G013.ij(la0 - 0.2, lo0 - 0.2); k1, m1 = G013.ij(la1 + 0.2, lo1 + 0.2)
    names = ("temperature_2m", "relative_humidity_2m", "sensible_heat_flux", "shortwave_radiation", "diffuse_radiation",
             "boundary_layer_height", "cloud_cover", "cloud_cover_low", "precipitation", "wind_u_component_10m", "wind_v_component_10m")
    sfc = dict(zip(names, POOL.map(lambda v: read_series("ncep_gfs013", v, G013, k0, k1, m0, m1, H0, H1), names)))
    hs013 = read_static("ncep_gfs013", G013, k0, k1, m0, m1)
    print(f"GFS 지표 {len(sfc)}개 변수 {time.time() - t_start:.0f}초")

    # ── 지점별 응답 만들기 ── (지점 고도는 미리 병렬로 읽는다; 위도 파일은 먼저 한 번씩 연다)
    for L in sorted({math.floor(la) for la, _ in points}): dem90(L + 0.5, 0.0)
    elevs = dict(zip(points, POOL.map(lambda p: dem90(*p), points)))
    print(f"지점 고도 {len(elevs)}개 {time.time() - t_start:.0f}초")
    tiles = {}
    for (lat, lon) in points:
        elev = elevs[(lat, lon)]
        ci, cj = G025.ij(lat, lon)
        a, b = land_cell(G025, hs_gfs025, i0, j0, ci, cj, lat, lon); a -= i0; b -= j0           # GFS 층별 값 칸
        ea, eb = land_cell(G025, hs_ec, i0, j0, ci, cj, lat, lon, elev); elat, elon = G025.latlon(ea, eb); ea -= i0; eb -= j0   # ECMWF 칸
        c, d = land_cell(G013, hs013, k0, m0, *G013.ij(lat, lon), lat, lon)
        glat, glon = G013.latlon(c, d); c -= k0; d -= m0
        elev = elevs[(lat, lon)]
        # GFS
        hourly = {"time": times}
        for p in GFS_LEVELS:
            hourly[f"temperature_{p}hPa"] = rnd(gfs025[f"temperature_{p}hPa"][a, b], 1)
            hourly[f"relative_humidity_{p}hPa"] = rnd(gfs025[f"relative_humidity_{p}hPa"][a, b], 0)
            hourly[f"geopotential_height_{p}hPa"] = rnd(gfs025[f"geopotential_height_{p}hPa"][a, b], 0)
            s, dd = speed_dir(gfs025[f"wind_u_component_{p}hPa"][a, b], gfs025[f"wind_v_component_{p}hPa"][a, b])
            hourly[f"wind_speed_{p}hPa"] = rnd(s, 2); hourly[f"wind_direction_{p}hPa"] = rnd(dd, 0)
        model_h = float(hs013[c, d])
        T = sfc["temperature_2m"][c, d] + (0.0 if model_h <= -999 else 0.0065 * (model_h - elev))   # 고도 보정 (바다 칸은 안 함)
        RH = np.clip(sfc["relative_humidity_2m"][c, d], 1, 100)
        g = np.log(RH / 100) + 17.625 * T / (243.04 + T); Td = 243.04 * g / (17.625 - g)
        msl = gfs025["pressure_msl"][a, b]
        ps = msl * (1 - 0.0065 * elev / (T + 273.15 + 0.0065 * elev)) ** 5.257
        sw = sfc["shortwave_radiation"][c, d]; df = sfc["diffuse_radiation"][c, d]
        s10, d10 = speed_dir(sfc["wind_u_component_10m"][c, d], sfc["wind_v_component_10m"][c, d])
        hourly.update({
            "temperature_2m": rnd(T, 1), "dew_point_2m": rnd(Td, 1), "surface_pressure": rnd(ps, 1),
            "wind_speed_10m": rnd(s10, 2), "wind_direction_10m": rnd(d10, 0),
            "boundary_layer_height": rnd(sfc["boundary_layer_height"][c, d], 0), "cape": rnd(gfs025["cape"][a, b], 0),
            "direct_radiation": rnd(sw - df, 1), "diffuse_radiation": rnd(df, 1),
            "sensible_heat_flux": rnd(sfc["sensible_heat_flux"][c, d], 1),
            "cloud_cover": rnd(sfc["cloud_cover"][c, d], 0), "cloud_cover_low": rnd(sfc["cloud_cover_low"][c, d], 0),
            "precipitation": rnd(sfc["precipitation"][c, d], 1),
        })
        gfs_obj = {"latitude": round(glat, 6), "longitude": round(glon, 6), "elevation": round(elev, 1), "hourly": hourly}
        # ECMWF
        eh = {"time": times}
        for p in ECMWF_LEVELS:
            s, dd = speed_dir(ec[f"wind_u_component_{p}hPa"][ea, eb], ec[f"wind_v_component_{p}hPa"][ea, eb])
            eh[f"wind_speed_{p}hPa"] = rnd(s, 2); eh[f"wind_direction_{p}hPa"] = rnd(dd, 0)
            eh[f"geopotential_height_{p}hPa"] = rnd(ec[f"geopotential_height_{p}hPa"][ea, eb], 0)
        s, dd = speed_dir(ec["wind_u_component_10m"][ea, eb], ec["wind_v_component_10m"][ea, eb])
        eh["wind_speed_10m"] = rnd(s, 2); eh["wind_direction_10m"] = rnd(dd, 0)
        ec_obj = {"latitude": round(elat, 6), "longitude": round(elon, 6), "elevation": round(elev, 1), "hourly": eh}
        key = f"{math.floor(lat)}_{math.floor(lon)}"
        tiles.setdefault(key, []).append(((lat, lon), gfs_obj, ec_obj))
    print(f"지점 {len(points)}개 {time.time() - t_start:.0f}초")

    # ── 타일 파일 + 목록 ──
    sub = "" if flat else "tiles/"     # flat: GitHub Releases 자산 이름에는 폴더가 없다
    os.makedirs(os.path.join(out, sub), exist_ok=True)
    runs = {m: meta(m)["last_run_initialisation_time"] for m in ("ecmwf_ifs025", "ncep_gfs025", "ncep_gfs013")}
    tag = "_".join(str(runs[m]) for m in sorted(runs))
    man = {"schema": 1, "created": int(time.time()), "runs": runs, "hours": [times[0], times[-1]], "step_deg": 0.25,
           "source": "Open-Meteo open data (CC-BY 4.0): ECMWF IFS 0.25, NOAA GFS", "tiles": {}}
    total = 0
    for key, items in sorted(tiles.items()):
        for kind, idx in (("gfs", 1), ("ecmwf", 2)):
            body = json.dumps({"points": [[p[0], p[1]] for p, *_ in items], "data": [it[idx] for it in items]}, separators=(",", ":")).encode()
            gz = gzip.compress(body, 9)
            name = f"{sub}{key}_{kind}_{tag}.json.gz"
            with open(os.path.join(out, name), "wb") as f: f.write(gz)
            man["tiles"].setdefault(key, {})[kind] = {"path": name, "sha256": hashlib.sha256(gz).hexdigest(), "bytes": len(gz)}
            total += len(gz)
    tmp = os.path.join(out, "manifest.json.tmp")
    with open(tmp, "w") as f: json.dump(man, f, separators=(",", ":"))
    os.replace(tmp, os.path.join(out, "manifest.json"))      # 목록은 마지막에 한 번에 바꾼다
    print(f"타일 {len(tiles)}개, 합계 {total // 1024}KB, 타일 평균 {total // max(1, len(tiles)) // 1024}KB, 전체 {time.time() - t_start:.0f}초")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--lat", nargs=2, type=float, default=[32.0, 40.0])
    ap.add_argument("--lon", nargs=2, type=float, default=[123.0, 133.0])
    ap.add_argument("--hours-back", type=int, default=3)
    ap.add_argument("--hours-ahead", type=int, default=60)
    ap.add_argument("--flat", action="store_true", help="타일을 하위 폴더 없이 (GitHub Releases 자산용)")
    a = ap.parse_args()
    build(a.out, a.lat, a.lon, a.hours_back, a.hours_ahead, a.flat)
