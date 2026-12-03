"""새 발표가 나왔는지 확인 (자동 작업 첫 단계). 배포된 manifest.json의 발표시각과 Open-Meteo 공개 데이터의 최신 발표를 비교한다.
출력: GitHub Actions 출력 파일에 build=true/false. 사용: python check_new.py <배포된 manifest URL>"""
import json, os, sys, urllib.request

MODELS = ("ecmwf_ifs025", "ncep_gfs025", "ncep_gfs013")
latest = {m: json.load(urllib.request.urlopen(f"https://openmeteo.s3.amazonaws.com/data/{m}/static/meta.json", timeout=30))["last_run_initialisation_time"] for m in MODELS}
try:
    have = json.load(urllib.request.urlopen(sys.argv[1], timeout=30)).get("runs", {})
except Exception as e:
    print("배포된 묶음 없음 또는 읽기 실패:", e); have = {}
new = {m: t for m, t in latest.items() if have.get(m, 0) < t}
build = bool(new)
print("최신", latest, "배포됨", have, "새 발표", new or "없음")
if "GITHUB_OUTPUT" in os.environ:
    with open(os.environ["GITHUB_OUTPUT"], "a") as f: f.write(f"build={'true' if build else 'false'}\n")
