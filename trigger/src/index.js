// 하이어 예보 묶음 — 매시간 GitHub 워크플로 실행 신호 (Cloudflare Workers 예약 실행)
// GitHub 자체 예약(cron)은 사용자가 적은 저장소에서 하루 2~3번만 돌아서 만들었다 (2026-12-08).
// 비밀값 GH_TOKEN: 이 저장소의 Actions 실행 권한만 있는 GitHub 키 (`wrangler secret put GH_TOKEN`)
const REPO = "peter7621111-lgtm/Higher-forecast";
const WORKFLOW = "build.yml";

async function dispatch(env) {
  const r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GH_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "higher-forecast-trigger",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  // 성공이면 204
  console.log(`dispatch ${r.status}`);
  if (r.status !== 204) throw new Error(`GitHub 응답 ${r.status}: ${await r.text()}`);
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(dispatch(env));
  },
};
