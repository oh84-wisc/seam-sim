// Stop 훅: sim/ 에 변경이 있으면 단위 테스트를 돌리고, 실패하면 멈추지 못하게 막는다.
// .venv 가 없거나 sim/ 변경이 없으면 조용히 건너뛴다.
import { readFileSync, existsSync } from "node:fs";
import { execFileSync, spawnSync } from "node:child_process";
import { join } from "node:path";

const input = JSON.parse(readFileSync(0, "utf8") || "{}");
if (input.stop_hook_active) process.exit(0); // 무한 반복 방지: 이미 한 번 막았으면 통과

const cwd = input.cwd || process.cwd();
const py = join(cwd, ".venv", "bin", "python");
if (!existsSync(py) || !existsSync(join(cwd, "sim", "tests"))) process.exit(0);

let changed = "";
try {
  changed = execFileSync("git", ["status", "--porcelain", "--", "sim"], { cwd, encoding: "utf8" });
} catch {}
if (!changed.trim()) process.exit(0);

const r = spawnSync(py, ["-W", "ignore", "-m", "unittest", "discover", "-s", "sim/tests"], { cwd, encoding: "utf8", timeout: 110000 });
if (r.status !== 0) {
  process.stderr.write(`[test-on-stop] 테스트가 실패했습니다. 고친 뒤 다시 끝내세요.\n${(r.stderr || "").slice(-1500)}\n`);
  process.exit(2);
}
process.exit(0);
