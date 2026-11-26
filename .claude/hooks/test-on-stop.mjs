// Stop 훅: sim/ 이나 web/src 에 변경이 있으면 바뀐 영역의 단위 테스트를 돌리고, 실패하면 멈추지 못하게 막는다.
// 영역을 모르는 sim/ 변경이면 전체 테스트를 돌린다. 전체 테스트는 커밋 전에 따로 돌린다.
// 아래 경우에는 조용히 건너뛴다.
//  - .venv 가 없거나 sim/ 에 커밋 안 된 변경이 없을 때
//  - 플랜 실행(오케스트레이션) 중일 때: 크리틱이 단위마다 테스트를 돌리므로 겹친다
//  - 마지막으로 통과한 뒤 sim/ 이 그대로일 때: 질문에만 답한 경우 2분 기다림을 없앤다
import { readFileSync, writeFileSync, existsSync, readdirSync } from "node:fs";
import { execFileSync, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { join } from "node:path";

const TEST_TIMEOUT_MS = 700000; // 테스트 한 번에 주는 최대 시간 (약 11분 40초). settings.json 의 timeout(720초)보다 짧아야 한다.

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

const changed = git(["status", "--porcelain", "--", "sim", "web/src"]);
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
  h.update(git(["diff", "HEAD", "--", "sim", "web/src"]));
  const untracked = git(["ls-files", "--others", "--exclude-standard", "--", "sim", "web/src"]).split("\n").filter(Boolean).sort();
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

// 바뀐 영역의 테스트만 고른다 (전체는 5분이 넘어서). 전체 테스트는 커밋 전에 따로 돌린다.
// 돌려주는 값: 테스트 파일 패턴 목록, 또는 전체를 돌려야 하면 null.
const AGENT_PATHS = [
  "sim/agent/",
  "sim/simulator/agent_routes.py",
  "sim/simulator/placeholders.py",
  "sim/tests/agent_support.py",
  "sim/agent_config.json",
  "sim/prompts.json",
  "sim/source_list.json",
  "sim/placeholders.json",
  "sim/demo_accounts.example.json",
];
function pickPatterns() {
  const files = git(["status", "--porcelain", "-uall", "--", "sim", "web/src"])
    .split("\n")
    .filter(Boolean)
    .map((line) => line.slice(3).split(" -> ").pop().replace(/^"|"$/g, ""));
  const patterns = new Set();
  for (const f of files) {
    if (/^sim\/tests\/test_[\w]+\.py$/.test(f)) patterns.add(f.slice("sim/tests/".length)); // 바뀐 테스트 파일 자신
    else if (AGENT_PATHS.some((p) => f === p || f.startsWith(p))) patterns.add("test_agent_*.py");
    else if (f === "sim/strings.json") {
      patterns.add("test_*config*.py"); // 문자열 키 검사
      patterns.add("test_web*static.py");
    } else if (f.startsWith("web/src/")) patterns.add("test_web*static.py");
    else return null; // 그 밖의 sim/ 변경은 영향 범위를 모르니 전체를 돌린다
  }
  return [...patterns];
}

// 테스트 한 묶음을 돌린다. 여러 패턴이면 차례로 돌리고, 시간은 모두 합쳐 TEST_TIMEOUT_MS 안에서 쓴다.
function runTests(patterns) {
  const runs = patterns === null ? [[]] : patterns.map((p) => ["-p", p]);
  const deadline = Date.now() + TEST_TIMEOUT_MS;
  for (const extra of runs) {
    const left = deadline - Date.now();
    if (left <= 0) return { error: { code: "ETIMEDOUT" } };
    const r = spawnSync(py, ["-W", "ignore", "-m", "unittest", "discover", "-s", "sim/tests", ...extra], {
      cwd,
      encoding: "utf8",
      timeout: left,
      maxBuffer: 64 * 1024 * 1024,
    });
    if (r.error || r.status !== 0) return r;
  }
  return { status: 0 };
}

const r = runTests(pickPatterns());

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
