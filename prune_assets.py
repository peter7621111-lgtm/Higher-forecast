"""배포 후 정리: 새 목록과 직전 목록에 있는 타일만 남기고 나머지 자산 이름을 출력한다(지울 목록).
직전 목록의 타일도 남기는 이유: 앱이 막 직전 목록을 받아 타일을 받는 중일 수 있다.
사용: python prune_assets.py <새 manifest> <직전 manifest 또는 없음> <현재 자산 이름 목록 파일>"""
import json, sys
def names(path):
    try: m = json.load(open(path))
    except Exception: return set()
    return {v["path"] for t in m.get("tiles", {}).values() for v in t.values()}
keep = names(sys.argv[1]) | names(sys.argv[2]) | {"manifest.json"}
for a in open(sys.argv[3]).read().split():
    if a not in keep: print(a)
