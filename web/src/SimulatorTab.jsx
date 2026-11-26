// The simulator tab. Login replaced the adult self-check, so the controls are always usable.
// All data loads from click handlers (face, treatment) with plain state, except the one-time
// start-up load of initialSelection (see "Start-up load" below).
// The view (front / profile) is plain state too: front when a face opens, kept across treatments.
// Safety path: when the backend says the session is on the safety path (face answer with
// safety_path true, or a 403 error.E_SAFETY_PATH from a detail / image route), the tab shows
// SafetyPathNotice instead of any treatment list, detail or illustration, for the rest of its life.
import { useRef, useState } from "react";
import NeutralNote from "./NeutralNote.jsx";
import FacePicker from "./FacePicker.jsx";
import TreatmentPicker from "./TreatmentPicker.jsx";
import TreatmentView from "./TreatmentView.jsx";
import EmptyState from "./EmptyState.jsx";
import StatusLine from "./StatusLine.jsx";
import ViewSwitcher from "./ViewSwitcher.jsx";
import SafetyPathNotice from "./SafetyPathNotice.jsx";
import { LoadingCover } from "./CompareSlider.jsx";
import { stopBlink } from "./blinkTimer.js";
import {
  loadFaces,
  requestJson,
  preloadTreatmentImages,
  releaseLinks,
  treatmentImageLinks,
} from "./api.js";

const SAFETY_ERROR = "error.E_SAFETY_PATH";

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

  // Switch the whole tab to the safety path: forget any detail and free its images.
  function enterSafetyPath(noticeKey) {
    // 번갈아 보기 타이머를 먼저 멈춘다 (안전 경로에는 상자가 없다).
    stopBlink();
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
      setFaces(await loadFaces());
      setFacesStatus("ok");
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
  const anyAvailable = !!treatments && treatments.some((x) => x.state === "available");
  // On the safety path nothing below the face list is shown except the notice.
  const showTreatments = !safetyNotice;

  return (
    <div>
      <h2 className="mb-3 text-lg font-semibold tracking-tight">{t("tab.title")}</h2>
      <NeutralNote t={t} />

      <StatusLine t={t} status={facesStatus} onRetry={fetchFaces} />
      {facesStatus === "ok" && faceList.length === 0 && <EmptyState t={t} />}
      {faceList.length > 0 && <FacePicker t={t} faces={faceList} selectedId={faceId} onPick={pickFace} />}

      {faceList.length > 0 && !faceId && <p className="mb-4 text-sm text-muted">{t("tab.choose_face_first")}</p>}
      {faceId && <StatusLine t={t} status={faceStatus} onRetry={() => pickFace(faceId)} />}

      {safetyNotice && <SafetyPathNotice t={t} noticeKey={safetyNotice} />}

      {showTreatments && treatments && treatments.length > 0 && (
        <TreatmentPicker
          t={t}
          treatments={treatments}
          selected={selected}
          reasonFor={reasonFor}
          view={view}
          onPick={pickTreatment}
        />
      )}
      {showTreatments && treatments && !anyAvailable && <EmptyState t={t} />}
      {showTreatments && anyAvailable && !selected && !reasonFor && (
        <p className="mb-4 text-sm text-muted">{t("tab.choose_treatment")}</p>
      )}

      {/* An unavailable treatment: the switcher still shows which view is chosen; the reason is the same. */}
      {showTreatments && reasonFor && <ViewSwitcher t={t} view={view} onPick={pickView} />}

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
        <TreatmentView strings={strings} t={t} detail={detail} view={view} onView={pickView} />
      )}
    </div>
  );
}
