// Stop 훅: sim/ 에 변경이 있으면 단위 테스트를 돌리고, 실패하면 멈추지 못하게 막는다.
// 아래 경우에는 조용히 건너뛴다.
//  - .venv 가 없거나 sim/ 에 커밋 안 된 변경이 없을 때
//  - 플랜 실행(오케스트레이션) 중일 때: 크리틱이 단위마다 테스트를 돌리므로 겹친다
//  - 마지막으로 통과한 뒤 sim/ 이 그대로일 때: 질문에만 답한 경우 2분 기다림을 없앤다
import { readFileSync, writeFileSync, existsSync, readdirSync } from "node:fs";
import { execFileSync, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { join } from "node:path";

const TEST_TIMEOUT_MS = 300000; // 테스트 한 번에 주는 최대 시간 (5분). settings.json 의 timeout(320초)보다 짧아야 한다.

const input = JSON.parse(readFileSync(0, "utf8") || "{}");
if (input.stop_hook_active) process.exit(0); // 무한 반복 방지: 이미 한 번 막았으면 통과

const cwd = input.cwd || process.cwd();
const py = join(cwd, ".venv", "bin", "python");
if (!existsSync(py) || !existsSync(join(cwd, "sim", "tests"))) process.exit(0);

// git 명령을 돌려 결과 글자를 돌려준다. 실패하면 빈 글자.
function git(args) {
  try {
    return execFileSync("git", args, { cwd, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
  } catch {
    return "";
  }
}

const changed = git(["status", "--porcelain", "--", "sim"]);
if (!changed.trim()) process.exit(0);

// 플랜이 실행 중인지 본다: 시작은 했고(pending 이 아닌 단위가 있음), completed 날짜가 없고, blocked 단위도 없으면 실행 중.
function planRunning() {
  const docs = join(cwd, "docs");
  if (!existsSync(docs)) return false;
  for (const name of readdirSync(docs)) {
    if (!name.endsWith("-plan.json")) continue;
    let plan;
    try {
      plan = JSON.parse(readFileSync(join(docs, name), "utf8"));
    } catch {
      continue; // 읽을 수 없는 파일은 무시
    }
    if (plan.completed) continue;
    const units = Array.isArray(plan.units) ? plan.units : Array.isArray(plan.tasks) ? plan.tasks : [];
    const started = units.some((u) => u.status && u.status !== "pending");
    const blocked = units.some((u) => u.status === "blocked");
    if (started && !blocked) return true;
  }
  return false;
}
if (planRunning()) process.exit(0);

// sim/ 의 현재 상태를 짧은 지문(해시)으로 만든다: HEAD + 바뀐 내용 + 새 파일 내용.
function simFingerprint() {
  const h = createHash("sha256");
  h.update(git(["rev-parse", "HEAD"]));
  h.update(git(["diff", "HEAD", "--", "sim"]));
  const untracked = git(["ls-files", "--others", "--exclude-standard", "--", "sim"]).split("\n").filter(Boolean).sort();
  for (const f of untracked) {
    h.update(f);
    try {
      h.update(readFileSync(join(cwd, f)));
    } catch {}
  }
  return h.digest("hex");
}

// 마지막 통과 지문은 .git 폴더 안에 둔다 (커밋되지 않는 곳).
const passFile = git(["rev-parse", "--path-format=absolute", "--git-path", "test-on-stop-pass"]).trim();
const fingerprint = simFingerprint();
if (passFile && existsSync(passFile) && readFileSync(passFile, "utf8").trim() === fingerprint) process.exit(0);

const r = spawnSync(py, ["-W", "ignore", "-m", "unittest", "discover", "-s", "sim/tests"], {
  cwd,
  encoding: "utf8",
  timeout: TEST_TIMEOUT_MS,
  maxBuffer: 64 * 1024 * 1024,
});

// 시간 초과는 실패와 따로 알린다: 고칠 버그가 있는 게 아니기 때문.
if (r.error && r.error.code === "ETIMEDOUT") {
  process.stderr.write(
    `[test-on-stop] 테스트가 ${TEST_TIMEOUT_MS / 1000}초 안에 끝나지 않았습니다 (tests timed out). 실패한 테스트는 없습니다. ` +
      `직접 한 번 돌려 시간을 확인하고, 계속 길면 owner 에게 알리세요.\n`
  );
  process.exit(2);
}
if (r.status !== 0) {
  process.stderr.write(`[test-on-stop] 테스트가 실패했습니다. 고친 뒤 다시 끝내세요.\n${(r.stderr || "").slice(-1500)}\n`);
  process.exit(2);
}

// 통과: 지문을 저장해 다음 멈춤 때 같은 상태면 건너뛴다.
if (passFile) {
  try {
    writeFileSync(passFile, fingerprint + "\n");
  } catch {}
}
process.exit(0);
