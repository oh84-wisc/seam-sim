// The simulator tab. Login replaced the adult self-check, so the controls are always usable.
// All data loads from click handlers (face, treatment) with plain state, except the one-time
// start-up load of initialSelection (see "Start-up load" below).
// The view (front / profile) is plain state too: front when a face opens, kept across treatments.
// A face may have a front view only (ADR 0017): the face's views go to the switcher, and when the
// chosen view is not one of them the tab shows the front view.
// Safety path: when the backend says the session is on the safety path (face answer with
// safety_path true, or a 403 error.E_SAFETY_PATH from a detail / image route), the tab shows
// SafetyPathNotice instead of any treatment list, detail or illustration, for the rest of its life.
// Upload placeholder (ADR 0017): the face picker's last card opens UploadPanel. The card shows only
// after a start-up check says this session is NOT on the safety path (the first face's answer has
// safety_path false), and it hides for good once the tab enters the safety path.
// Camera: stopped by the panel's capture / close handlers, by enterSafetyPath, and by leaveTab,
// the ref callback on this tab's root element that React calls with null when the tab goes away
// (tab change, logout, lost session). App.jsx is not changed for this.
import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import NeutralNote from "./NeutralNote.jsx";
import FacePicker from "./FacePicker.jsx";
import TreatmentPicker from "./TreatmentPicker.jsx";
import TreatmentView from "./TreatmentView.jsx";
import EmptyState from "./EmptyState.jsx";
import StatusLine from "./StatusLine.jsx";
import ViewSwitcher, { VIEWS } from "./ViewSwitcher.jsx";
import SafetyPathNotice from "./SafetyPathNotice.jsx";
import { LoadingCover } from "./CompareSlider.jsx";
import { stopBlink } from "./blinkTimer.js";
import UploadPanel from "./UploadPanel.jsx";
import * as camera from "./camera.js";
import {
  loadFaces,
  requestJson,
  preloadTreatmentImages,
  releaseLinks,
  treatmentImageLinks,
} from "./api.js";

const SAFETY_ERROR = "error.E_SAFETY_PATH";

// 탭 떠나기 처리: 이 탭의 맨 바깥 요소에 붙인 ref 콜백이다. React 는 탭이 사라질 때
// (다른 탭으로 감, 로그아웃, 세션 끊김) 이 함수를 null 로 부른다. 그때 카메라를 끈다.
// 모듈 함수라서 다시 그릴 때마다 불리지 않는다 (붙을 때 한 번, 떨어질 때 한 번).
function leaveTab(node) {
  if (node === null) {
    camera.stop();
  }
}

function facePath(faceId) {
  return "/api/sim/faces/" + encodeURIComponent(faceId);
}

function treatmentPath(faceId, treatment) {
  return facePath(faceId) + "/treatments/" + encodeURIComponent(treatment);
}

export default function SimulatorTab({ strings, t, initialFaces, initialSelection }) {
  // initialSelection ({ faceId, treatment } or null) comes from the chat's illustration offer "yes".
  const start = initialSelection || null;
  const [faces, setFaces] = useState(initialFaces);
  const [facesStatus, setFacesStatus] = useState(initialFaces ? "ok" : "error");
  const [faceId, setFaceId] = useState(start ? start.faceId : null);
  const [treatments, setTreatments] = useState(null);
  const [faceStatus, setFaceStatus] = useState(start ? "loading" : "idle");
  const [selected, setSelected] = useState(start ? start.treatment : null);
  const [detail, setDetail] = useState(null);
  const [detailStatus, setDetailStatus] = useState(start ? "loading" : "idle");
  const [reasonFor, setReasonFor] = useState(null);
  // The safety path notice key (string) once the backend said "safety path"; null otherwise.
  const [safetyNotice, setSafetyNotice] = useState(null);
  // Which view the images show: "front" or "profile".
  const [view, setView] = useState("front");
  // Counter so that only the answer to the latest click is used.
  const latest = useRef(0);
  // Local copies (blob: links) of the images now shown; freed when another answer replaces them.
  const shownLinks = useRef([]);
  // Start-up load guard: true once the initialSelection load has been started.
  const startedInitial = useRef(false);
  // 업로드 카드: 안전 경로가 아니라고 확인된 뒤에만 보인다 (확인 전에는 숨김).
  const [uploadAllowed, setUploadAllowed] = useState(false);
  // 업로드 패널(대화 상자)이 열려 있는지.
  const [uploadOpen, setUploadOpen] = useState(false);
  // 업로드 카드 버튼 (패널을 닫으면 초점을 여기로 돌린다).
  const uploadCardRef = useRef(null);
  // 업로드 카드 확인을 한 번만 시작하게 막는 표시.
  const startedUploadCheck = useRef(false);

  // --- Start-up load (no effect hook) -----------------------------------------------------
  // App gives this component a new key every time the chat's illustration offer gets a "yes",
  // so a new SimulatorTab is created with initialSelection. Its first render starts the load
  // right here, guarded by the startedInitial ref so it runs exactly once per mounted tab.
  // The state above already starts as "loading" for that face and treatment, and
  // openSelection does its first state update only after its first await (the fetch), so
  // nothing is set during this render. main.jsx does not use StrictMode, so there is no
  // double first render; the ref guard would cover it anyway.
  if (start && !startedInitial.current) {
    startedInitial.current = true;
    openSelection(start.faceId, start.treatment);
  }
  // 업로드 카드 확인도 같은 방식으로 첫 그림에서 한 번만 시작한다 (첫 줄이 fetch 라 그리는 중에 상태를 바꾸지 않는다).
  if (!startedUploadCheck.current && initialFaces && initialFaces.faces && initialFaces.faces.length > 0) {
    startedUploadCheck.current = true;
    checkUploadAllowed(initialFaces.faces[0].face_id);
  }

  // 이 세션이 안전 경로인지 첫 얼굴의 답(safety_path)으로 본다. 아니라고 확인되면 카드를 보인다.
  // 오류나 안전 경로면 카드를 숨긴 채로 둔다 (모르면 숨긴다).
  async function checkUploadAllowed(id) {
    const res = await requestJson(facePath(id));
    if (res.ok && res.data && res.data.safety_path === false) {
      setUploadAllowed(true);
    }
  }

  // 카드 클릭: 패널을 연다.
  function openUpload() {
    setUploadOpen(true);
  }

  // 패널 닫기: 카메라를 끄고, 패널을 없애고(사진도 같이 사라짐), 초점을 카드로 돌린다.
  function closeUpload() {
    camera.stop();
    // flushSync: 대화 상자를 먼저 화면에서 없앤다. 모달이 열려 있는 동안에는 뒤쪽 카드가
    // 잠겨 있어서(inert) 초점을 받을 수 없기 때문이다.
    flushSync(() => setUploadOpen(false));
    if (uploadCardRef.current) {
      uploadCardRef.current.focus();
    }
  }

  // 사진 확인이 안전 경로라고 답함: 패널을 닫고 탭 전체를 안전 경로로 바꾼다 (카드도 숨는다).
  function uploadSafetyPath() {
    camera.stop();
    setUploadOpen(false);
    enterSafetyPath(null);
  }

  // Switch the whole tab to the safety path: forget any detail and free its images.
  function enterSafetyPath(noticeKey) {
    // 번갈아 보기 타이머를 먼저 멈춘다 (안전 경로에는 상자가 없다).
    stopBlink();
    // 안전 경로에는 사진 기능이 없다: 카메라를 끄고 패널을 닫는다.
    camera.stop();
    setUploadOpen(false);
    latest.current++;
    setSafetyNotice(noticeKey || "notice.safety_path_sim");
    setSelected(null);
    setDetail(null);
    setDetailStatus("idle");
    setReasonFor(null);
    releaseLinks(shownLinks.current);
    shownLinks.current = [];
  }

  async function fetchFaces() {
    setFacesStatus("loading");
    try {
      const list = await loadFaces();
      setFaces(list);
      setFacesStatus("ok");
      // 처음에 얼굴 목록이 없었으면 업로드 카드 확인을 여기서 시작한다.
      if (!startedUploadCheck.current && list && list.faces && list.faces.length > 0) {
        startedUploadCheck.current = true;
        await checkUploadAllowed(list.faces[0].face_id);
      }
    } catch {
      setFacesStatus("error");
    }
  }

  // Ask for a face's treatment list. Returns the list, or null (error or safety path, already shown).
  async function fetchFaceTreatments(ticket, id) {
    const res = await requestJson(facePath(id));
    if (ticket !== latest.current) return null;
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) {
        enterSafetyPath(null);
        setFaceStatus("ok");
      } else {
        setFaceStatus("error");
      }
      return null;
    }
    setTreatments(res.data.treatments || []);
    setFaceStatus("ok");
    if (res.data.safety_path) {
      // The list may still show (every item is no_example), but no illustration anywhere.
      enterSafetyPath(res.data.notice_key);
      return null;
    }
    return res.data.treatments || [];
  }

  // Ask for one treatment's detail. Returns the answer, or null (stale, error or safety path).
  async function requestDetail(ticket, id, treatment) {
    const res = await requestJson(treatmentPath(id, treatment));
    if (ticket !== latest.current) return null;
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) {
        enterSafetyPath(null);
      } else {
        setDetailStatus("error");
      }
      return null;
    }
    return res.data;
  }

  // Show a detail whose images (both views) were already downloaded by preloadTreatmentImages.
  async function showDetail(ticket, id, treatment, data, loaded) {
    if (ticket !== latest.current) {
      releaseLinks(loaded.localLinks);
      return;
    }
    // Some image did not download: ask the detail route again. If the session went onto the
    // safety path meanwhile (403 error.E_SAFETY_PATH), show the notice, never a broken image.
    if (loaded.localLinks.length < treatmentImageLinks(data).length) {
      const again = await requestJson(treatmentPath(id, treatment));
      if (ticket !== latest.current) {
        releaseLinks(loaded.localLinks);
        return;
      }
      if (!again.ok && again.error === SAFETY_ERROR) {
        releaseLinks(loaded.localLinks);
        enterSafetyPath(null);
        return;
      }
    }
    releaseLinks(shownLinks.current);
    shownLinks.current = loaded.localLinks;
    setDetail(loaded.detail);
    setDetailStatus("ok");
  }

  // Start-up: open the preselected face, then its treatment's illustration.
  // The first line is the fetch (await), so no state is set while the first render runs.
  async function openSelection(id, treatment) {
    const ticket = ++latest.current;
    const list = await fetchFaceTreatments(ticket, id);
    if (!list) {
      if (ticket === latest.current) {
        setSelected(null);
        setDetailStatus("idle");
      }
      return;
    }
    const item = list.find((x) => x.treatment === treatment);
    if (!item || item.state !== "available") {
      // Not shown on this face after all: show the neutral reason like a click would.
      setSelected(null);
      setDetailStatus("idle");
      setReasonFor(item ? item.treatment : null);
      return;
    }
    const data = await requestDetail(ticket, id, treatment);
    if (!data) return;
    // Load both views' images now, so the switcher swaps them at once.
    const loaded = await preloadTreatmentImages(data);
    await showDetail(ticket, id, treatment, data, loaded);
  }

  // Face click: load the treatment list for that face.
  async function pickFace(id) {
    // 다른 얼굴: 번갈아 보기 타이머를 먼저 멈춘다.
    stopBlink();
    const ticket = ++latest.current;
    setFaceId(id);
    // A new face always opens in the front view.
    setView("front");
    setTreatments(null);
    setSelected(null);
    setDetail(null);
    releaseLinks(shownLinks.current);
    shownLinks.current = [];
    setDetailStatus("idle");
    setReasonFor(null);
    setFaceStatus("loading");
    await fetchFaceTreatments(ticket, id);
  }

  // Treatment click: available -> load the illustration; otherwise show the neutral reason.
  // The view is NOT changed here: the chosen view stays when the treatment changes.
  async function pickTreatment(item) {
    // 다른 시술: 번갈아 보기 타이머를 먼저 멈춘다.
    stopBlink();
    if (safetyNotice) return;
    if (item.state !== "available") {
      latest.current++;
      setSelected(null);
      setDetail(null);
      setDetailStatus("idle");
      setReasonFor(reasonFor === item.treatment ? null : item.treatment);
      return;
    }
    const ticket = ++latest.current;
    setReasonFor(null);
    setSelected(item.treatment);
    setDetail(null);
    setDetailStatus("loading");
    const data = await requestDetail(ticket, faceId, item.treatment);
    if (!data) return;
    // Load both views' images here (in the click handler), so the switcher swaps them at once.
    const loaded = await preloadTreatmentImages(data);
    await showDetail(ticket, faceId, item.treatment, data, loaded);
  }

  // View button click: only the shown images change (the slider starts again at its default).
  function pickView(name) {
    // 다른 보기: 번갈아 보기 타이머를 먼저 멈춘다 (새 상자가 원본부터 다시 시작한다).
    stopBlink();
    setView(name);
  }

  const faceList = faces && faces.faces ? faces.faces : [];
  // 고른 얼굴에 있는 보기 목록. 샘플 얼굴 항목에는 views 가 없으니 정면과 측면 둘 다로 본다.
  const faceItem = faceList.find((x) => x.face_id === faceId);
  const faceViews = faceItem && Array.isArray(faceItem.views) && faceItem.views.length > 0 ? faceItem.views : VIEWS;
  // 고른 보기가 이 얼굴에 없으면 (예: 정면 사진만 있는 얼굴) 정면을 보인다.
  const shownView = faceViews.includes(view) ? view : "front";
  const anyAvailable = !!treatments && treatments.some((x) => x.state === "available");
  // On the safety path nothing below the face list is shown except the notice.
  const showTreatments = !safetyNotice;
  // 업로드 카드: 안전 경로가 아니라고 확인됐고, 탭이 안전 경로로 바뀌지 않았을 때만.
  const showUpload = uploadAllowed && !safetyNotice;

  return (
    <div ref={leaveTab}>
      <h2 className="mb-3 text-lg font-semibold tracking-tight">{t("tab.title")}</h2>
      <NeutralNote t={t} />

      <StatusLine t={t} status={facesStatus} onRetry={fetchFaces} />
      {facesStatus === "ok" && faceList.length === 0 && <EmptyState t={t} />}
      {faceList.length > 0 && (
        <FacePicker
          t={t}
          faces={faceList}
          selectedId={faceId}
          onPick={pickFace}
          showUpload={showUpload}
          onOpenUpload={openUpload}
          uploadCardRef={uploadCardRef}
        />
      )}
      {showUpload && uploadOpen && <UploadPanel t={t} onClose={closeUpload} onSafetyPath={uploadSafetyPath} />}

      {faceList.length > 0 && !faceId && <p className="mb-4 text-sm text-muted">{t("tab.choose_face_first")}</p>}
      {faceId && <StatusLine t={t} status={faceStatus} onRetry={() => pickFace(faceId)} />}

      {safetyNotice && <SafetyPathNotice t={t} noticeKey={safetyNotice} />}

      {showTreatments && treatments && treatments.length > 0 && (
        <TreatmentPicker
          t={t}
          treatments={treatments}
          selected={selected}
          reasonFor={reasonFor}
          view={shownView}
          onPick={pickTreatment}
        />
      )}
      {showTreatments && treatments && !anyAvailable && <EmptyState t={t} />}
      {showTreatments && anyAvailable && !selected && !reasonFor && (
        <p className="mb-4 text-sm text-muted">{t("tab.choose_treatment")}</p>
      )}

      {/* An unavailable treatment: the switcher still shows which view is chosen; the reason is the same. */}
      {showTreatments && reasonFor && <ViewSwitcher t={t} view={shownView} views={faceViews} onPick={pickView} />}

      {showTreatments && selected && (
        <StatusLine
          t={t}
          status={detailStatus}
          onRetry={() => pickTreatment({ treatment: selected, state: "available" })}
        />
      )}
      {/* While the detail and its images download: a shimmer box where the illustration will be.
          Hidden under reduced motion, where the still loading line above is enough. */}
      {showTreatments && selected && detailStatus === "loading" && (
        <div className="relative mb-4 h-64 max-w-sm overflow-hidden rounded-xl border border-line shadow-card motion-reduce:hidden">
          <LoadingCover t={t} withLabel={false} />
        </div>
      )}
      {showTreatments && detail && (
        <TreatmentView
          strings={strings}
          t={t}
          detail={detail}
          view={shownView}
          views={faceViews}
          onView={pickView}
        />
      )}
    </div>
  );
}
