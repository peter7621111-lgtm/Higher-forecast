# Higher-forecast

패러글라이딩 비행 보조 앱 **하이어**가 쓰는 **한반도 예보 묶음**을 자동으로 만드는 저장소입니다.

- 매시 23분에 새 예보 발표를 확인합니다. 새 발표가 있으면 묶음을 만들어 [`latest` 릴리스](../../releases/tag/latest)에 올립니다.
- 앱은 `manifest.json`을 보고 필요한 1°×1° 타일만 받습니다. 그래서 사용자 수와 관계없이 예보 API 사용 한도를 쓰지 않습니다.
- 각 타일은 Open-Meteo API 지점 응답과 같은 모양의 JSON(gzip)입니다. 같은 발표에서 API와 같은 값이 나오는지 검증했습니다.

## 데이터 출처

- [Open-Meteo](https://open-meteo.com) 공개 데이터 (AWS `s3://openmeteo`, CC-BY 4.0)
- ECMWF IFS 0.25° (ECMWF Open Data, CC-BY 4.0), NOAA GFS (공공 데이터)
- 지점 고도: Copernicus DEM 90m (Open-Meteo 공개 데이터 경유)

## 직접 만들기

```bash
pip install -r requirements.txt
python build_bundle.py --out out            # 한반도 전체 (약 13분, 약 12MB)
python build_bundle.py --out out --lat 36 37 --lon 128 129   # 타일 1개 시험
```
