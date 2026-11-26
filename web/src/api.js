// Small helpers for talking to the local backend.
// Every call is a plain fetch to a relative /api path (same machine, no outside network).
// The session cookie is sent with every call (credentials "same-origin").

// --- "Signed out" hook -------------------------------------------------------
// The app registers one function here. Any 401 answer (session gone) calls it,
// so the app can go back to the login page. Login and the start-up session check
// pass quiet401 because a 401 there is a normal answer, not a lost session.
let onUnauthorized = null;

export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn;
}

function reportUnauthorized() {
  if (onUnauthorized) {
    onUnauthorized();
  }
}

// Fetch JSON; throw when the server answers with an error status.
// Used by the simulator tab. A 401 also calls the signed-out hook.
export async function getJson(path) {
  const res = await fetch(path, { headers: { Accept: "application/json" }, credentials: "same-origin" });
  if (!res.ok) {
    if (res.status === 401) {
      reportUnauthorized();
    }
    throw new Error("http " + res.status);
  }
  return res.json();
}

// Send one JSON request and never throw. The answer is always one plain object:
//   success: { ok: true, status, data }
//   failure: { ok: false, status, error, field, support_key }
//            error is the server's string key (for example "error.E_LOGIN_FAILED"),
//            or null when the server could not be reached (status 0) or sent no key.
export async function requestJson(path, { method = "GET", body, quiet401 = false } = {}) {
  const options = { method, headers: { Accept: "application/json" }, credentials: "same-origin" };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, options);
  } catch {
    return { ok: false, status: 0, error: null, field: null, support_key: null };
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (res.ok) {
    return { ok: true, status: res.status, data };
  }
  if (res.status === 401 && !quiet401) {
    reportUnauthorized();
  }
  const info = data && typeof data === "object" ? data : {};
  return {
    ok: false,
    status: res.status,
    error: typeof info.error === "string" ? info.error : null,
    field: info.field || null,
    support_key: info.support_key || null,
  };
}

// --- Auth ---------------------------------------------------------------------
// signup / login / me answer data = { account: { id, birth_date } }.

export function signup(id, password, birthDate) {
  return requestJson("/api/auth/signup", { method: "POST", body: { id, password, birth_date: birthDate } });
}

export function login(id, password) {
  // A wrong ID or password is a 401 with "error.E_LOGIN_FAILED": not a lost session.
  return requestJson("/api/auth/login", { method: "POST", body: { id, password }, quiet401: true });
}

export function logout() {
  return requestJson("/api/auth/logout", { method: "POST", body: {}, quiet401: true });
}

export function currentAccount() {
  // Start-up check: a 401 just means "not signed in yet".
  return requestJson("/api/auth/me", { quiet401: true });
}

// --- Health profile ---------------------------------------------------------
// Profile shape: { <field>: { none: bool, text: string|null } }; a missing field = not answered.
// loadProfile -> data = { profile }; saveProfile -> data = { profile, findings }.

export function loadProfile() {
  return requestJson("/api/account/profile");
}

export function saveProfile(profile) {
  return requestJson("/api/account/profile", { method: "PUT", body: { profile } });
}

export function loadStrings() {
  return getJson("/api/strings");
}

export function loadFaces() {
  return getJson("/api/sim/faces");
}

export function loadFaceTreatments(faceId) {
  return getJson("/api/sim/faces/" + encodeURIComponent(faceId));
}

export function loadTreatment(faceId, treatment) {
  return getJson(
    "/api/sim/faces/" + encodeURIComponent(faceId) + "/treatments/" + encodeURIComponent(treatment)
  );
}

// Every image link of a treatment answer (both views: original and illustration only;
// there is no outline picture any more, ADR 0014).
export function treatmentImageLinks(detail) {
  const links = [];
  const views = detail && detail.views ? detail.views : {};
  for (const name of Object.keys(views)) {
    for (const kind of ["original", "illustration"]) {
      if (views[name] && views[name][kind]) {
        links.push(views[name][kind]);
      }
    }
  }
  return links;
}

// Download every image of a treatment answer now (called from click handlers only), and return
// a copy of the answer whose view links point at the downloaded copies (blob: links in this page).
// The backend sends images with "no-store", so a normal browser cache would not keep them;
// with these local copies the view switcher swaps images at once, without a new request.
// A link that fails to download keeps its server link (the image then loads as usual).
export async function preloadTreatmentImages(detail) {
  const links = treatmentImageLinks(detail);
  const local = {};
  await Promise.all(
    links.map(async (src) => {
      try {
        const res = await fetch(src);
        if (res.ok) {
          local[src] = URL.createObjectURL(await res.blob());
        }
      } catch {
        // keep the server link
      }
    })
  );
  const views = {};
  for (const name of Object.keys(detail.views || {})) {
    views[name] = {};
    for (const kind of Object.keys(detail.views[name])) {
      const src = detail.views[name][kind];
      views[name][kind] = local[src] || src;
    }
  }
  return { detail: { ...detail, views }, localLinks: Object.values(local) };
}

// Free downloaded copies that are no longer shown.
export function releaseLinks(links) {
  for (const link of links) {
    URL.revokeObjectURL(link);
  }
}

// --- Upload placeholder photo check (ADR 0017) --------------------------------
// The only place a photo leaves the page: POST /api/sim/photo-check?view=front|profile with the
// raw image bytes as the body (not multipart, not JSON). Nothing is stored anywhere.
// Answer: the same plain object as requestJson. data = { ok, reason_key, minutes }.

// 백엔드가 받는 사진 크기의 끝 (10 MB). 이보다 크면 보내지 않는다.
export const PHOTO_MAX_BYTES = 10 * 1024 * 1024;

export async function photoCheck(view, blob) {
  // 너무 큰 사진은 보내지 않고 바로 거절한다 (백엔드도 같은 키 error.E_BAD_REQUEST 로 거절한다).
  // 서버가 본문을 읽기 전에 끊으면 브라우저에는 네트워크 오류로 보일 수 있어서 여기서 먼저 막는다.
  if (!blob || blob.size === 0 || blob.size > PHOTO_MAX_BYTES) {
    return { ok: false, status: 413, error: "error.E_BAD_REQUEST", field: null, support_key: null };
  }
  const path = "/api/sim/photo-check?view=" + encodeURIComponent(view);
  let res;
  try {
    // 본문은 사진 바이트 그대로. 이 주소 말고 어디에도 사진을 보내지 않는다.
    res = await fetch(path, {
      method: "POST",
      headers: { Accept: "application/json" },
      credentials: "same-origin",
      body: blob,
    });
  } catch {
    // 서버에 닿지 못함 (네트워크 오류): 화면은 error.E_NETWORK 를 보인다.
    return { ok: false, status: 0, error: null, field: null, support_key: null };
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (res.ok) {
    return { ok: true, status: res.status, data };
  }
  if (res.status === 401) {
    reportUnauthorized();
  }
  const info = data && typeof data === "object" ? data : {};
  return {
    ok: false,
    status: res.status,
    error: typeof info.error === "string" ? info.error : null,
    field: null,
    support_key: null,
  };
}

// --- Making-state refresh timer (face builder T10) ---------------------------------------------
// While a built face's treatment is being made (state "making"), the simulator tab asks for that
// face's treatment list again every few seconds, so each treatment's state (making -> ready, or
// unavailable) shows without a reload. Plain module timer with setTimeout, no React hook: the
// same pattern as buildPoll.js, but its own slot, so it never stops the builder's build-status poll.
// stopMakingPoll() is called when the face changes, the builder opens, the built face is deleted,
// the safety path switches on, the simulator tab is left (leaveTab, App's openTab) and on logout;
// it also stops by itself once its element (the simulator tab) is gone from the page.

// 지금 기다리는 타이머 번호 (0 = 없음).
let makingTimeoutId = 0;
// 돌기 번호: 멈추거나 새로 시작할 때마다 1 씩 늘린다. 늦게 온 답이 멈춘 타이머를 다시 켜지 못하게 한다.
let makingRunId = 0;

// 만드는 중인 시술을 다시 묻는 간격 (3초). 예시 그림 하나는 몇 분 걸리므로 이 정도면 충분하다.
export const MAKING_POLL_MS = 3000;

// 타이머를 시작한다. element 는 시뮬레이터 탭 요소, onPoll 은 목록을 한 번 다시 묻는 함수다.
// onPoll 이 false 를 돌려주면 (만드는 중인 것이 없음, 안전 경로, 다른 얼굴 등) 멈춘다.
// 이미 돌던 타이머는 먼저 멈춘다. 다음 물음은 앞의 답이 온 뒤에만 잡는다 (요청이 쌓이지 않게).
export function startMakingPoll(element, onPoll, ms = MAKING_POLL_MS) {
  stopMakingPoll();
  if (!element) {
    return;
  }
  const myRun = makingRunId;
  const wait = Math.max(ms, 250);

  async function tick() {
    makingTimeoutId = 0;
    if (myRun !== makingRunId) return;
    // 스스로 멈추기: 탭이 사라졌으면 (다른 탭, 로그아웃 등) 묻지 않고 끝낸다.
    if (!element.isConnected) {
      stopMakingPoll();
      return;
    }
    let again = true;
    try {
      again = (await onPoll()) !== false;
    } catch {
      again = true; // 한 번 실패해도 다음 번에 다시 묻는다
    }
    // 답을 기다리는 동안 멈췄으면 다시 켜지 않는다.
    if (myRun !== makingRunId) return;
    if (!again) {
      stopMakingPoll();
      return;
    }
    makingTimeoutId = window.setTimeout(tick, wait);
  }

  makingTimeoutId = window.setTimeout(tick, wait);
}

// 타이머를 멈춘다. 아무것도 돌지 않을 때 불러도 괜찮다.
export function stopMakingPoll() {
  makingRunId++;
  if (makingTimeoutId) {
    window.clearTimeout(makingTimeoutId);
    makingTimeoutId = 0;
  }
}

// 지금 타이머가 기다리는 중인지 (화면 검사용).
export function isMakingPolling() {
  return makingTimeoutId !== 0;
}
