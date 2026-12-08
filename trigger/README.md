# 실행 신호 (Cloudflare Workers)

GitHub 자체 예약(cron)이 하루 2~3번만 돌아서(2026-12-08 확인), Cloudflare Workers 예약 실행이 매시 23분에 `build.yml`을 실행시킨다.
워크플로는 새 발표가 있을 때만 묶음을 만든다.

- 배포: `npx wrangler@4.20.0 deploy` (이 폴더에서)
- 비밀값: `npx wrangler@4.20.0 secret put GH_TOKEN`
  - 이 저장소만, 권한은 Actions: Read and write인 GitHub fine-grained 키
- 키 만료 전에 새로 발급해 다시 넣어야 한다.
- 비용: Cloudflare Workers 무료 요금제(예약 실행 포함) 안에서 동작한다. 하루 24회 실행.
