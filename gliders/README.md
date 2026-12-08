# 하이어 글라이더 목록 (`gliders.json`)

하이어 앱이 써멀 순상승률(공기 상승 − 내 기체 선회 침하)을 계산할 때 쓰는 패러글라이더 목록입니다.
앱은 이 파일을 하루 한 번 받아 갑니다. 비행 중에는 받지 않습니다.

## 원칙

- **사람이 직접 입력하고, 사람이 검토한 뒤 합칩니다.** 자동 수집(스크래핑)은 하지 않습니다.
- **출처는 제조사 공식 제원**(모델 페이지·카탈로그)입니다. 시험기관 사이트의 자료는 쓰지 않습니다.
- **선회 침하율(`thermalingSinkMs`)은 0.8~1.8 m/s 안이어야 합니다.** 범위를 벗어나면 PR 검사와 앱이 모두 목록 전체를 거부합니다(이중 검증).

## 기체 추가·수정 방법

1. 이 저장소에서 `gliders/gliders.json`을 고치는 PR을 엽니다.
2. 맨 위 `version`을 올립니다. 형식은 `YYYY.MM.DD-번호`이고, 같은 날 두 번째 수정이면 `-2`입니다.
3. 기체를 추가할 때는 아래 형식을 따릅니다.

```json
{
  "id": "ozone-rush-6",
  "brand": "Ozone",
  "model": "Rush 6",
  "aliases": ["오존 러시 6"],
  "deprecated": false,
  "sizes": [
    {
      "sizeId": "ozone-rush-6-ms",
      "label": "MS",
      "grade": "EN_B",
      "weightMinKg": 75,
      "weightMaxKg": 95,
      "thermalingSinkMs": 1.15,
      "sinkSource": "ESTIMATED_GRADE_ONLY",
      "flatAreaM2": 24.2
    }
  ]
}
```

| 칸 | 뜻 |
|---|---|
| `id`, `sizeId` | 소문자·숫자·`-`만 씁니다. 목록 안에서 겹치면 안 됩니다. 한 번 정한 값은 바꾸지 않습니다(사용자 선택이 이 값으로 저장됨). |
| `grade` | `EN_A`, `EN_B`, `EN_C`, `EN_D`, `CCC`, `TANDEM`, `MINIWING`, `UNKNOWN`(등급 없음) |
| `weightMinKg`~`weightMaxKg` | 인증 이륙 중량입니다. 없으면 제조사 권장 중량을 씁니다. |
| `thermalingSinkMs` | 선회 침하율입니다. 제조사가 공개하지 않으면 등급 추정치를 씁니다: A 1.20, B 1.15, C 1.10, D 1.05, CCC 1.00, 탠덤 1.30. |
| `sinkSource` | `OFFICIAL`(제조사 공개) 또는 `ESTIMATED_GRADE_ONLY`(등급 추정) |
| 선택 칸 | `trimSpeedKmh`, `glideRatio`, `minSinkMs`, `flatAreaM2` (공개된 경우만) |

4. 단종된 기체는 지우지 말고 `"deprecated": true`로 둡니다. 그 기체를 고른 사용자가 있기 때문입니다.
5. PR 설명에 출처(제조사 페이지 주소)를 적습니다.
6. 자동 검사(`글라이더 목록 검사`)가 통과하고 검토자가 확인하면 합칩니다.

## 내 컴퓨터에서 미리 검사

```
python gliders/validate_gliders.py gliders/gliders.json
```
