// The simulator tab. All data loads from click handlers (gate, face, treatment) with plain state.
// The view (front / profile) is plain state too: front when a face opens, kept across treatments.
import { useRef, useState } from "react";
import AdultGate from "./AdultGate.jsx";
import NeutralNote from "./NeutralNote.jsx";
import LockedNotice from "./LockedNotice.jsx";
import FacePicker from "./FacePicker.jsx";
import TreatmentPicker from "./TreatmentPicker.jsx";
import TreatmentView from "./TreatmentView.jsx";
import EmptyState from "./EmptyState.jsx";
import StatusLine from "./StatusLine.jsx";
import ViewSwitcher from "./ViewSwitcher.jsx";
import { loadFaces, loadFaceTreatments, loadTreatment, preloadTreatmentImages, releaseLinks } from "./api.js";

export default function SimulatorTab({ strings, t, initialFaces }) {
  const [adult, setAdult] = useState(false);
  const [faces, setFaces] = useState(initialFaces);
  const [facesStatus, setFacesStatus] = useState(initialFaces ? "ok" : "error");
  const [faceId, setFaceId] = useState(null);
  const [treatments, setTreatments] = useState(null);
  const [faceStatus, setFaceStatus] = useState("idle");
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailStatus, setDetailStatus] = useState("idle");
  const [reasonFor, setReasonFor] = useState(null);
  // Which view the images show: "front" or "profile".
  const [view, setView] = useState("front");
  // Counter so that only the answer to the latest click is used.
  const latest = useRef(0);
  // Local copies (blob: links) of the images now shown; freed when another answer replaces them.
  const shownLinks = useRef([]);

  const locked = !adult;

  // Gate checkbox. Checking it unlocks the controls (and loads faces if the first load failed).
  function onGate(checked) {
    setAdult(checked);
    if (checked && !faces) {
      fetchFaces();
    }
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

  // Face click: load the treatment list for that face.
  async function pickFace(id) {
    if (locked) return;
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
    try {
      const data = await loadFaceTreatments(id);
      if (ticket !== latest.current) return;
      setTreatments(data.treatments || []);
      setFaceStatus("ok");
    } catch {
      if (ticket !== latest.current) return;
      setFaceStatus("error");
    }
  }

  // Treatment click: available -> load the illustration; otherwise show the neutral reason.
  // The view is NOT changed here: the chosen view stays when the treatment changes.
  async function pickTreatment(item) {
    if (locked) return;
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
    try {
      const data = await loadTreatment(faceId, item.treatment);
      if (ticket !== latest.current) return;
      // Load both views' images here (in the click handler), so the switcher swaps them at once.
      const loaded = await preloadTreatmentImages(data);
      if (ticket !== latest.current) {
        releaseLinks(loaded.localLinks);
        return;
      }
      releaseLinks(shownLinks.current);
      shownLinks.current = loaded.localLinks;
      setDetail(loaded.detail);
      setDetailStatus("ok");
    } catch {
      if (ticket !== latest.current) return;
      setDetailStatus("error");
    }
  }

  // View button click: only the shown images change (the slider starts again at its default).
  function pickView(name) {
    if (locked) return;
    setView(name);
  }

  const faceList = faces && faces.faces ? faces.faces : [];
  const anyAvailable = !!treatments && treatments.some((x) => x.state === "available");

  return (
    <div>
      <h2 className="mb-3 text-lg font-semibold">{t("tab.title")}</h2>
      <AdultGate t={t} checked={adult} onChange={onGate} />
      <NeutralNote t={t} />
      <LockedNotice t={t} locked={locked} />

      <StatusLine t={t} status={facesStatus} onRetry={fetchFaces} locked={locked} />
      {facesStatus === "ok" && faceList.length === 0 && <EmptyState t={t} />}
      {faceList.length > 0 && (
        <FacePicker t={t} faces={faceList} selectedId={faceId} locked={locked} onPick={pickFace} />
      )}

      {faceList.length > 0 && !faceId && <p className="mb-4 text-sm text-slate-400">{t("tab.choose_face_first")}</p>}
      {faceId && (
        <StatusLine t={t} status={faceStatus} onRetry={() => pickFace(faceId)} locked={locked} />
      )}
      {treatments && treatments.length > 0 && (
        <TreatmentPicker
          t={t}
          treatments={treatments}
          selected={selected}
          reasonFor={reasonFor}
          view={view}
          locked={locked}
          onPick={pickTreatment}
        />
      )}
      {treatments && !anyAvailable && <EmptyState t={t} />}
      {anyAvailable && !selected && !reasonFor && (
        <p className="mb-4 text-sm text-slate-400">{t("tab.choose_treatment")}</p>
      )}

      {/* An unavailable treatment: the switcher still shows which view is chosen; the reason is the same. */}
      {reasonFor && <ViewSwitcher t={t} view={view} locked={locked} onPick={pickView} />}

      {selected && (
        <StatusLine
          t={t}
          status={detailStatus}
          onRetry={() => pickTreatment({ treatment: selected, state: "available" })}
          locked={locked}
        />
      )}
      {detail && (
        <TreatmentView strings={strings} t={t} detail={detail} view={view} onView={pickView} locked={locked} />
      )}
    </div>
  );
}
