// PreToolUse(Bash) 훅: 이미지·로그·평가점수·모델 가중치·.env 가 git에 들어가는 것을 막는다.
// 1) git add 에서 금지 파일을 직접 지정하거나 -f/--force 를 쓰면 차단
// 2) git commit 직전에 스테이징된 파일 목록을 검사해서 금지 파일이 있으면 차단
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";

const input = JSON.parse(readFileSync(0, "utf8") || "{}");
const cmd = String(input.tool_input?.command || "");

// 금지 패턴: 이미지, 로그, 평가점수, 모델 가중치, .env, 로컬 데이터 폴더
const FORBIDDEN = [
  /\.(png|jpe?g|webp|heic|gif)$/i,
  /\.(safetensors|gguf|ckpt|pt|bin|task)$/i,
  /\.log$/i,
  /(^|\/)\.env(\..*)?$/,
  /(^|\/)ratings[^/]*\.json$/i,
  /(^|\/)(logs|conversations|uploads|photos|faces)\//,
];
const bad = (p) => FORBIDDEN.some((re) => re.test(p));

function block(msg) {
  process.stderr.write(`[block-sensitive-git] ${msg}\n`);
  process.exit(2);
}

// 명령을 && ; | 기준으로 나눠서 git add / git commit 이 들어 있는지 본다
for (const part of cmd.split(/&&|\|\||;|\|/)) {
  const words = part.trim().split(/\s+/);
  const gi = words.indexOf("git");
  if (gi === -1) continue;
  const sub = words[gi + 1];

  if (sub === "add") {
    const args = words.slice(gi + 2);
    if (args.some((a) => a === "-f" || a === "--force")) block("git add -f 는 금지입니다 (.gitignore 를 무시하게 됩니다).");
    const hit = args.filter((a) => !a.startsWith("-")).find(bad);
    if (hit) block(`'${hit}' 는 커밋하면 안 되는 파일입니다 (이미지/로그/평가점수/가중치/.env).`);
  }

  if (sub === "commit") {
    let staged = "";
    try {
      staged = execFileSync("git", ["diff", "--cached", "--name-only"], { cwd: input.cwd || process.cwd(), encoding: "utf8" });
    } catch {}
    const hit = staged.split("\n").filter(Boolean).find(bad);
    if (hit) block(`스테이징된 '${hit}' 는 커밋하면 안 되는 파일입니다. git restore --staged 로 빼 주세요.`);
  }
}
process.exit(0);
