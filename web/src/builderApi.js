// Calls to the face builder routes (/api/builder/*, see sim/simulator/builder_routes.py).
// Every function returns the plain answer object of requestJson and never throws:
//   success: { ok: true, status, data }   failure: { ok: false, status, error, ... }
// A 401 (session gone) goes to the app's signed-out hook inside requestJson.
// A 403 error.E_SAFETY_PATH means the session is on the safety path: the caller closes the builder.
import { requestJson } from "./api.js";

const BASE = "/api/builder";

// 고르기 표: 특징, 값, 기본값, 주의, 맞음 미리보기, 오늘 남은 만들기, 쓸 수 있는지.
export function loadBuilderTable() {
  return requestJson(BASE + "/table");
}

// 고른 값으로 어떤 예시 그림을 보여 줄 수 있는지 (맞음 미리보기) 와 주의 목록.
export function loadFitPreview(picks) {
  return requestJson(BASE + "/fit-preview", { method: "POST", body: { picks } });
}

// 만들기 시작. 답은 빌드 상태 (state "running").
export function startBuild(picks) {
  return requestJson(BASE + "/build", { method: "POST", body: { picks } });
}

// 지금 빌드 상태 (상태 확인 타이머가 부른다).
export function loadBuildStatus() {
  return requestJson(BASE + "/build");
}

// 돌고 있는 빌드 취소 (지금 부르는 호출이 끝난 뒤 멈춘다).
export function cancelBuild() {
  return requestJson(BASE + "/build/cancel", { method: "POST", body: {} });
}

// 후보 하나를 내가 만든 얼굴로 고른다. 이미 만든 얼굴이 있으면 replace 가 true 여야 바뀐다
// (아니면 409 error.E_CONFIRM_REPLACE).
export function pickCandidate(candidate, replace) {
  return requestJson(BASE + "/pick", { method: "POST", body: { candidate, replace: !!replace } });
}

// 만든 얼굴과 그 예시 그림을 모두 지운다 (T10 의 지우기 버튼이 쓴다).
export function deleteBuiltFace() {
  return requestJson(BASE + "/built-face", { method: "DELETE" });
}
