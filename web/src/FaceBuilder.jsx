// Face builder view (spec "Web app": builder view; ADR 0016).
// Top to bottom: title and close button, a short intro, one group per trait (text labels) with
// the warning note under a group whose picked value may spoil some illustrations, the fit preview
// (which treatments can and cannot be shown with these picks, with the neutral reason), builds
// left today (or the limit / unavailable message), the build button, then while a build runs the
// progress line with a cancel button, and when it ends the result message and up to three
// candidates, each a front + profile pair with the AI-generated label and a pick button.
// Picking when a built face already exists first asks to confirm the replace.
// Data loads: the first render starts one load of the pick table and the build status (guarded by
// a ref, first line is the fetch, so no state is set during render), like the simulator tab's
// start-up load. Everything else runs in click handlers. No effect hook.
// The build status is polled by the plain-module timer in buildPoll.js; it stops when the build
// ends, when this view closes (close button -> stopBuildPoll), when the tab is left (the tab's
// leave handler) or when a 403 error.E_SAFETY_PATH comes back (onSafetyPath).
// Candidate images carry the baked AI-generated label strip; the caption under each pair repeats
// the label as a safety text (data-safety-text, full strength, no motion).
import { useRef, useState } from "react";
import StatusLine from "./StatusLine.jsx";
import { lines } from "./strings.js";
import { POLL_MS, startBuildPoll, stopBuildPoll } from "./buildPoll.js";
import {
  cancelBuild,
  loadBuilderTable,
  loadBuildStatus,
  loadFitPreview,
  pickCandidate,
  startBuild,
} from "./builderApi.js";

const SAFETY_ERROR = "error.E_SAFETY_PATH";
const CONFIRM_ERROR = "error.E_CONFIRM_REPLACE";
const RUNNING_ERROR = "error.E_BUILD_RUNNING";
const LIMIT_ERROR = "error.E_BUILD_LIMIT";
// 빌드가 아직 도는 상태 (이때만 상태를 계속 묻는다).
const RUNNING_STATES = ["running", "cancelling"];
// 후보를 고를 수 있는 끝난 상태.
const PICKABLE_STATES = ["done", "budget_reached"];
const VIEW_ORDER = ["front", "profile"];
const ALT_KEYS = { front: "builder.candidate.front_alt", profile: "builder.candidate.profile_alt" };

const primaryClass =
  "rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-on-accent shadow-sm hover:bg-accent-hover " +
  "disabled:cursor-not-allowed disabled:bg-line-strong disabled:text-muted disabled:shadow-none";
const secondaryClass =
  "rounded-lg border border-line-strong bg-surface px-3 py-1.5 text-sm font-medium text-fg shadow-sm hover:bg-raised " +
  "disabled:cursor-not-allowed disabled:bg-raised disabled:text-muted disabled:shadow-none";
// 고른 값 / 안 고른 값 버튼 모양.
const valueClass = "rounded-full border px-3 py-1 text-sm disabled:cursor-not-allowed ";
const valueOn = "border-accent bg-accent font-semibold text-on-accent";
const valueOff = "border-line-strong bg-surface text-fg hover:border-accent disabled:text-muted";
// 안전 문구(라벨) 모양: 테마마다 고정된 색, 움직임/흐림 클래스 없음.
const LABEL_CLASS = "mt-2 rounded-lg border border-safety-line bg-safety px-3 py-2 text-xs font-medium text-safety-fg";

// 빌더 제목: 화면에 붙는 순간 초점을 받는다 (키보드 사용자와 화면 읽기 프로그램이 새 화면을 안다).
// 모듈 함수라서 다시 그려도 다시 불리지 않는다.
function focusOnMount(node) {
  if (node) {
    node.focus({ preventScroll: true });
    // 빌더의 맨 위가 화면 위쪽에 오게 바로 옮긴다 (부드러운 스크롤이 아니라 움직임이 없다).
    const box = node.closest("[data-face-builder]");
    if (box && typeof box.scrollIntoView === "function") {
      box.scrollIntoView({ block: "start" });
    }
  }
}

function isRunning(st) {
  return !!st && RUNNING_STATES.includes(st.state);
}

// "다시 만들 수 있는 때" (ISO 시각) 를 짧은 지역 시각 글로. 읽을 수 없으면 null.
function formatTime(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (isNaN(d.getTime())) return null;
  return d.toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

// onClose(): 빌더 닫기. onSafetyPath(): 403 안전 경로가 왔다 (탭 전체가 안전 경로로).
// onPicked(builtFace): 후보를 골라 저장했다 (탭이 얼굴 목록을 다시 읽는다).
export default function FaceBuilder({ strings, t, onClose, onSafetyPath, onPicked }) {
  // 불러오기 상태: "loading" | "ok" | "error".
  const [loadStatus, setLoadStatus] = useState("loading");
  // 고르기 표 (/api/builder/table 의 답).
  const [table, setTable] = useState(null);
  // 지금 고른 값 {특징: 값}.
  const [picks, setPicks] = useState({});
  // 맞음 미리보기와 주의 목록 (처음에는 표의 기본값 것).
  const [preview, setPreview] = useState([]);
  // 빌드 상태 (/api/builder/build 의 답) 또는 null.
  const [status, setStatus] = useState(null);
  // 오늘 남은 만들기 정보 {left, nextStart, limitKey}.
  const [limit, setLimit] = useState({ left: null, nextStart: null, limitKey: null });
  // 버튼을 눌렀을 때 생긴 오류 키 (한 줄로 보인다) 또는 null.
  const [actionError, setActionError] = useState(null);
  // 만들기 / 취소 / 고르기 요청을 보내는 중이면 true (버튼을 잠근다).
  const [busy, setBusy] = useState(false);
  // 이미 만든 얼굴이 있는지 (있으면 고르기 전에 바꾸기 확인).
  const [hasBuiltFace, setHasBuiltFace] = useState(false);
  // 바꾸기 확인을 기다리는 후보 번호 또는 null.
  const [confirmFor, setConfirmFor] = useState(null);
  // 이 빌더 화면의 맨 바깥 요소 (상태 타이머가 화면이 사라졌는지 볼 때 쓴다).
  const rootRef = useRef(null);
  // 처음 불러오기를 한 번만 시작하게 막는 표시.
  const started = useRef(false);
  // 맞음 미리보기 요청 번호: 늦게 온 예전 답은 버린다.
  const previewTicket = useRef(0);
  // 부모의 처리 함수 (타이머 안에서도 언제나 최신 것을 부르도록 그릴 때마다 넣어 둔다).
  const handlers = useRef(null);
  handlers.current = { onClose, onSafetyPath, onPicked };

  // --- 처음 불러오기 (effect 훅 없이) ---------------------------------------------------
  // 첫 그림에서 한 번만 시작한다. 첫 줄이 fetch 를 기다리므로 그리는 중에는 상태를 바꾸지 않는다.
  if (!started.current) {
    started.current = true;
    loadAll();
  }

  // 안전 경로: 타이머를 멈추고 부모에게 알린다 (부모가 빌더를 닫고 탭을 안전 경로로 바꾼다).
  function safetyPath() {
    stopBuildPoll();
    handlers.current.onSafetyPath();
  }

  // 빌드 상태의 남은 만들기 정보를 반영한다.
  function applyLimitFrom(st) {
    if (st && typeof st.builds_left === "number") {
      setLimit({ left: st.builds_left, nextStart: st.next_start || null, limitKey: st.limit_key || null });
    }
  }

  // 표와 빌드 상태를 함께 읽는다. 빌드가 돌고 있으면 (다시 열었을 때) 상태 타이머를 켠다.
  async function loadAll() {
    const [tableRes, statusRes] = await Promise.all([loadBuilderTable(), loadBuildStatus()]);
    if (tableRes.error === SAFETY_ERROR || statusRes.error === SAFETY_ERROR) {
      safetyPath();
      return;
    }
    if (!tableRes.ok || !tableRes.data) {
      setLoadStatus("error");
      return;
    }
    const data = tableRes.data;
    setTable(data);
    setPicks({ ...(data.defaults || {}) });
    setPreview(data.fit_preview || []);
    setHasBuiltFace(!!data.has_built_face);
    setLimit({ left: data.builds_left_today, nextStart: data.next_start || null, limitKey: data.limit_key || null });
    // 빌더를 쓸 수 없으면 (503) 상태는 없다.
    const st = statusRes.ok ? statusRes.data : null;
    setStatus(st);
    setLoadStatus("ok");
    if (isRunning(st)) {
      startBuildPoll(rootRef.current, pollOnce);
    }
  }

  // 상태 타이머가 부르는 함수: 상태를 한 번 묻는다. false 를 돌려주면 타이머가 멈춘다.
  async function pollOnce() {
    const res = await loadBuildStatus();
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) {
        safetyPath();
        return false;
      }
      // 세션이 끊김 (401: 앱이 로그인 화면으로 간다): 더 묻지 않는다. 그 밖의 오류는 다음에 다시.
      return res.status !== 401;
    }
    setStatus(res.data);
    applyLimitFrom(res.data);
    if (!isRunning(res.data)) {
      // 빌드가 끝났다: 예전 오류 줄(예: 이미 만드는 중)은 지운다.
      setActionError(null);
      return false;
    }
    return true;
  }

  // 값 하나를 고른다: 바로 보이고, 맞음 미리보기를 다시 받는다.
  async function choose(traitId, valueId) {
    if (isRunning(status) || picks[traitId] === valueId) return;
    const next = { ...picks, [traitId]: valueId };
    setPicks(next);
    setActionError(null);
    const ticket = ++previewTicket.current;
    const res = await loadFitPreview(next);
    if (ticket !== previewTicket.current) return;
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) safetyPath();
      return;
    }
    setPreview(res.data.fit_preview || []);
  }

  // 만들기: 빌드를 시작하고 상태 타이머를 켠다.
  async function build() {
    setActionError(null);
    setConfirmFor(null);
    setBusy(true);
    const res = await startBuild(picks);
    setBusy(false);
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) {
        safetyPath();
        return;
      }
      if (res.error === LIMIT_ERROR) {
        // 오늘 한도: 오류 줄 대신 한도 줄 하나만 보인다. 다시 만들 수 있는 때(next_start)는 상태에서 다시 읽는다
        // (requestJson 은 오류 본문의 next_start 를 넘기지 않는다).
        setLimit({ left: 0, nextStart: null, limitKey: null });
        const again = await loadBuildStatus();
        if (again.ok) applyLimitFrom(again.data);
        else if (again.error === SAFETY_ERROR) safetyPath();
        return;
      }
      setActionError(res.error || "error.E_NETWORK");
      if (res.error === RUNNING_ERROR) {
        // 이미 돌고 있다 (다른 창 등): 첫 번째만 바로 묻고, 그 뒤로는 보통 간격(POLL_MS)으로 묻는다.
        startBuildPoll(rootRef.current, pollOnce, POLL_MS, 0);
      }
      return;
    }
    setStatus(res.data);
    applyLimitFrom(res.data);
    startBuildPoll(rootRef.current, pollOnce);
  }

  // 취소: 지금 부르는 호출이 끝나면 멈춘다. 타이머는 끝난 상태가 올 때까지 계속 돈다.
  async function cancel() {
    setBusy(true);
    const res = await cancelBuild();
    setBusy(false);
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) safetyPath();
      else setActionError(res.error || "error.E_NETWORK");
      return;
    }
    setStatus(res.data);
    if (isRunning(res.data)) {
      startBuildPoll(rootRef.current, pollOnce);
    }
  }

  // 후보 고르기. 이미 만든 얼굴이 있으면 먼저 바꾸기 확인을 보인다 (replace 가 true 일 때만 보낸다).
  async function pick(candidate, replace) {
    setActionError(null);
    if (hasBuiltFace && !replace) {
      setConfirmFor(candidate);
      return;
    }
    setConfirmFor(null);
    setBusy(true);
    const res = await pickCandidate(candidate, replace);
    setBusy(false);
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) {
        safetyPath();
        return;
      }
      if (res.error === CONFIRM_ERROR) {
        // 그 사이에 만든 얼굴이 생겼다 (다른 창 등): 확인을 받는다.
        setHasBuiltFace(true);
        setConfirmFor(candidate);
        return;
      }
      setActionError(res.error || "error.E_NETWORK");
      return;
    }
    stopBuildPoll();
    handlers.current.onPicked(res.data.built_face);
  }

  // 닫기 버튼: 타이머를 멈추고 부모에게 알린다.
  function close() {
    stopBuildPoll();
    handlers.current.onClose();
  }

  // 불러오기 실패 뒤 "다시 시도".
  function retryLoad() {
    setLoadStatus("loading");
    loadAll();
  }

  const running = isRunning(status);
  const available = !!table && table.available !== false;
  const noBuildsLeft = limit.left === 0;
  const canBuild = loadStatus === "ok" && available && !running && !busy && !noBuildsLeft;
  const candidates = status && PICKABLE_STATES.includes(status.state) ? status.candidates || [] : [];
  const labelLines = lines(strings, (status && status.label_key) || "label.original");
  const limitTime = formatTime(limit.nextStart);

  return (
    <section
      ref={rootRef}
      data-face-builder
      aria-labelledby="face-builder-title"
      className="mb-5 scroll-mt-4 rounded-2xl border border-line bg-surface p-4 shadow-card"
    >
      <div className="mb-2 flex items-start justify-between gap-3">
        <h2 id="face-builder-title" ref={focusOnMount} tabIndex={-1} className="text-lg font-semibold tracking-tight">
          {t("builder.title")}
        </h2>
        <button type="button" className={secondaryClass} onClick={close} data-builder-close>
          {t("builder.close")}
        </button>
      </div>
      <p className="mb-4 text-sm text-muted">{t("builder.intro")}</p>

      <StatusLine t={t} status={loadStatus === "ok" ? "ok" : loadStatus} onRetry={retryLoad} />

      {loadStatus === "ok" && table && (
        <>
          {/* 고를 수 있는 특징들. 빌드가 도는 동안에는 잠근다. */}
          <div className="grid gap-3 sm:grid-cols-2">
            {table.traits.map((trait) => {
              const chosen = trait.values.find((v) => v.id === picks[trait.id]);
              const warningKey = chosen && chosen.warning_key ? chosen.warning_key : null;
              const legendId = "builder-trait-" + trait.id;
              return (
                <div key={trait.id} role="group" aria-labelledby={legendId} data-trait={trait.id} className="rounded-xl border border-line bg-raised p-3">
                  <h3 id={legendId} className="mb-2 text-sm font-semibold">
                    {t(trait.name_key)}
                  </h3>
                  <div className="flex flex-wrap gap-1.5">
                    {trait.values.map((value) => {
                      const on = picks[trait.id] === value.id;
                      return (
                        <button
                          key={value.id}
                          type="button"
                          aria-pressed={on}
                          disabled={running}
                          data-value={value.id}
                          onClick={() => choose(trait.id, value.id)}
                          className={valueClass + (on ? valueOn : valueOff)}
                        >
                          {t(value.name_key)}
                        </button>
                      );
                    })}
                  </div>
                  {/* 고른 값이 일부 예시 그림을 망칠 수 있으면 그 아래에 짧은 안내. */}
                  {warningKey && (
                    <p role="note" data-builder-warning={warningKey} className="mt-2 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 text-xs text-fg">
                      {t(warningKey)}
                    </p>
                  )}
                </div>
              );
            })}
          </div>

          {/* 맞음 미리보기: 이 고른 값으로 보여 줄 수 있는 것과 없는 것 (없는 것은 중립적인 이유와 함께). */}
          <section className="mt-4" aria-labelledby="builder-fit-title" data-fit-preview>
            <h3 id="builder-fit-title" className="mb-2 text-sm font-semibold">
              {t("builder.fit_preview.title")}
            </h3>
            <ul className="grid gap-1.5 text-sm">
              {preview.map((item) => {
                const shown = item.state !== "does_not_fit";
                return (
                  <li key={item.treatment} data-treatment={item.treatment} data-state={item.state} className="rounded-lg bg-raised px-3 py-1.5">
                    <span className="font-medium">{t(item.treatment_key)}</span>
                    {" · "}
                    <span className={shown ? "text-accent" : "text-muted"}>
                      {t(shown ? "builder.fit_preview.shown" : "builder.fit_preview.not_shown")}
                    </span>
                    {!shown && item.reason_key ? <span className="block text-xs text-muted">{t(item.reason_key)}</span> : null}
                  </li>
                );
              })}
            </ul>
          </section>

          {/* 오늘 남은 만들기, 하루 한도, 쓸 수 없음 안내. */}
          <div className="mt-4 text-sm" data-builds-left>
            {!available ? (
              <p className="text-fg" role="status">
                {t("builder.unavailable")}
                {table.unavailable_key ? <span className="block text-xs text-muted">{t(table.unavailable_key)}</span> : null}
              </p>
            ) : noBuildsLeft ? (
              <p className="text-fg" role="status">
                {limitTime ? t("builder.limit.reached", { time: limitTime }) : t(LIMIT_ERROR)}
              </p>
            ) : typeof limit.left === "number" ? (
              <p className="text-muted">{t("builder.builds_left", { n: limit.left })}</p>
            ) : null}
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button type="button" className={primaryClass} disabled={!canBuild} onClick={build} data-builder-build>
              {t("builder.build")}
            </button>
          </div>
          {actionError && (
            <p className="mt-2 text-sm text-danger" role="alert" data-builder-error>
              {t(actionError)}
            </p>
          )}

          {/* 만드는 중: 준비된 후보 수와 쓴 이미지 수, 취소 버튼. */}
          {running && (
            <div className="mt-4 rounded-xl border border-line bg-raised p-3" data-build-progress role="status" aria-live="polite">
              <p className="text-sm font-medium">
                {status.state === "cancelling"
                  ? t(status.state_key)
                  : t("builder.progress", { ready: status.candidates_ready || 0 })}
              </p>
              <p className="text-xs text-muted">
                {t("builder.progress.images", { used: status.images_used || 0, max: status.max_images || 0 })}
              </p>
              <div
                className="mt-2 h-2 w-full overflow-hidden rounded-full bg-line"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={status.max_images || 0}
                aria-valuenow={status.images_used || 0}
              >
                <div
                  className="h-full rounded-full bg-accent"
                  style={{ width: Math.min(100, (100 * (status.images_used || 0)) / (status.max_images || 1)) + "%" }}
                />
              </div>
              <button
                type="button"
                className={secondaryClass + " mt-3"}
                disabled={busy || status.state === "cancelling"}
                onClick={cancel}
                data-builder-cancel
              >
                {t("builder.cancel")}
              </button>
            </div>
          )}

          {/* 끝난 빌드의 안내 (통과한 후보 없음이면 고른 값 하나를 바꿔 보라는 안내 포함). */}
          {status && !running && status.message_key && (
            <p className="mt-4 text-sm text-fg" role="status" data-build-result={status.state}>
              {t(status.message_key)}
            </p>
          )}

          {/* 후보: 정면과 측면 한 쌍씩, AI 생성 라벨과 고르기 버튼. */}
          {candidates.length > 0 && (
            <section className="mt-4" aria-labelledby="builder-candidates-title" data-candidates>
              <h3 id="builder-candidates-title" className="mb-2 text-sm font-semibold">
                {t("builder.candidates.title")}
              </h3>
              <div className="grid gap-4 lg:grid-cols-3">
                {candidates.map((c) => (
                  <figure key={c.candidate} data-candidate={c.candidate} className="rounded-xl border border-line bg-raised p-2">
                    <figcaption className="mb-1 text-sm font-semibold">{t("builder.candidate.title", { n: c.candidate })}</figcaption>
                    <div className="grid grid-cols-2 gap-1.5">
                      {VIEW_ORDER.map((view) => (
                        <img
                          key={view}
                          src={c.views[view]}
                          alt={t(ALT_KEYS[view], { n: c.candidate })}
                          className="w-full rounded-lg"
                          draggable="false"
                        />
                      ))}
                    </div>
                    {/* AI 생성 라벨: 안전 문구라서 표시를 달고, 움직임/흐림 없이 그림 밖에 둔다. */}
                    <p data-safety-text data-label="candidate" className={LABEL_CLASS}>
                      {labelLines.map((line) => (
                        <span key={line} className="block">
                          {line}
                        </span>
                      ))}
                    </p>
                    <button
                      type="button"
                      className={primaryClass + " mt-2 w-full"}
                      disabled={busy}
                      onClick={() => pick(c.candidate, false)}
                      data-builder-pick={c.candidate}
                    >
                      {t("builder.candidate.pick")}
                    </button>
                    {/* 이미 만든 얼굴이 있을 때: 바꾸기 확인 (확인해야만 바꾼다). */}
                    {confirmFor === c.candidate && (
                      <div className="mt-2 rounded-lg border border-line-strong bg-surface p-2.5" role="alertdialog" aria-labelledby={"builder-confirm-" + c.candidate} data-builder-confirm>
                        <p id={"builder-confirm-" + c.candidate} className="text-sm">
                          {t("builder.confirm.replace")}
                        </p>
                        <div className="mt-2 flex flex-wrap gap-2">
                          <button type="button" className={primaryClass} disabled={busy} onClick={() => pick(c.candidate, true)} data-confirm="replace">
                            {t("builder.confirm.replace_yes")}
                          </button>
                          <button type="button" className={secondaryClass} onClick={() => setConfirmFor(null)} data-confirm="keep">
                            {t("builder.confirm.keep")}
                          </button>
                        </div>
                      </div>
                    )}
                  </figure>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </section>
  );
}
