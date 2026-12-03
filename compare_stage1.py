"""
묶음과 API의 써멀 계산(Stage 1) 비교 입력 만들기 (docs/14 3번 동등성).
지역 타일마다 가장 높은 예보 지점(육지)을 골라, 묶음의 지점 응답과 같은 변수의 API 응답을 나란히 저장한다.
그다음 `./gradlew :core-weather:test --tests '*BundleStage1CompareExperiment*'`로 비교한다(실험 시험).

사용: python compare_stage1.py <묶음 폴더> <출력 폴더(core-weather/build/stage1compare)>
비용: 지점 10개 × GFS 변수 약 78개 → Open-Meteo 약 80.
"""
import glob, gzip, json, os, sys, urllib.request

TILES = {"33_126": "jeju", "35_129": "busan", "37_126": "seoul", "37_128": "pyeongchang", "38_128": "seorak",
         "36_127": "daejeon", "35_127": "gwangju", "36_129": "yeongdeok", "34_126": "haenam", "36_128": "danyang"}

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
for key, name in TILES.items():
    if not glob.glob(f"{src}/tiles/{key}_gfs_*.json.gz"): continue
    tile = json.loads(gzip.decompress(open(glob.glob(f"{src}/tiles/{key}_gfs_*.json.gz")[0], "rb").read()))
    k = max(range(len(tile["data"])), key=lambda i: tile["data"][i]["elevation"])
    lat, lon = tile["points"][k]; obj = tile["data"][k]
    vars_ = [v for v in obj["hourly"] if v != "time"]
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&models=gfs_global&hourly={','.join(vars_)}"
           "&past_hours=3&forecast_hours=48&wind_speed_unit=ms&timeformat=unixtime&timezone=GMT")
    api = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ParaForecastNav/0.1"}), timeout=60).read().decode()
    json.dump(obj, open(f"{out}/{name}_bundle.json", "w"))
    open(f"{out}/{name}_api.json", "w").write(api)
    print(name, lat, lon, "고도", obj["elevation"])
