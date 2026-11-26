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
// Face builder (ADR 0016): after the same start-up check (not on the safety path), the start pop-up
// (BuilderPopup) shows once per login session (not when the tab opens from a chat offer), and the
// face picker gets an open button beside its heading. FaceBuilder replaces the treatment area while
// open. Its build-status timer (buildPoll.js) is stopped by closeBuilder, by leaveTab and by
// enterSafetyPath; on the safety path the pop-up, the button and the builder are all gone.
// After a pick the face list is loaded again (and handed to the app with onFacesLoaded).
// Built face in the simulator (ADR 0015, T10): the picker shows it as its own named card (name_key).
// Its treatments have states: ready opens the comparison box (with the auto-checked badge), making
// opens a waiting state (asking for it moves it to the front of the queue), the rest show their
// neutral reason. While any treatment of the chosen built face is making, a second plain-module
// timer (startMakingPoll in api.js; its own slot, so the builder's build poll is untouched) asks
// for the face's list again every few seconds; a finished waiting treatment then opens by itself.
// That timer stops on a face change, when the builder opens, on delete, on the safety path and on
// tab leave (leaveTab, App's openTab, logout). The delete button sits beside the open button
// (only while a built face exists) and asks for a confirmation first. On the safety path the built
// face (and any real face) card is removed from the list at once, also from the app's cached list
// (onFacesLoaded), so a later tab open does not show it either. onFaceChosen tells the app which
// face is in use, so a chat illustration offer opens on that face (App.jsx).
import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import NeutralNote from "./NeutralNote.jsx";
import FacePicker from "./FacePicker.jsx";
import TreatmentPicker, { canOpen, canShow } from "./TreatmentPicker.jsx";
import TreatmentView, { WaitingView } from "./TreatmentView.jsx";
import EmptyState from "./EmptyState.jsx";
import StatusLine from "./StatusLine.jsx";
import ViewSwitcher, { VIEWS } from "./ViewSwitcher.jsx";
import SafetyPathNotice from "./SafetyPathNotice.jsx";
import { LoadingCover } from "./CompareSlider.jsx";
import { stopBlink } from "./blinkTimer.js";
import UploadPanel from "./UploadPanel.jsx";
import * as camera from "./camera.js";
import BuilderPopup, { popupSeen } from "./BuilderPopup.jsx";
import FaceBuilder from "./FaceBuilder.jsx";
import { stopBuildPoll } from "./buildPoll.js";
import { deleteBuiltFace } from "./builderApi.js";
import {
  loadFaces,
  requestJson,
  preloadTreatmentImages,
  releaseLinks,
  treatmentImageLinks,
  startMakingPoll,
  stopMakingPoll,
} from "./api.js";

const SAFETY_ERROR = "error.E_SAFETY_PATH";
// 만드는 중 다시 묻기가 이만큼 연달아 실패하면 멈춘다.
const MAX_POLL_ERRORS = 5;
// 만든 얼굴 항목의 kind (목록에서 지우기 버튼을 보일지 정할 때 쓴다).
const BUILT_KIND = "built";

// 지금 붙어 있는 탭 요소 (만드는 중 새로 묻기 타이머가 탭이 사라졌는지 볼 때 쓴다).
let tabNode = null;

// 안전 경로에서는 샘플 얼굴만 남긴다 (실제 인물 얼굴과 만든 얼굴 항목에는 kind 가 있다).
function sampleFacesOnly(list) {
  if (!list || !Array.isArray(list.faces)) return list;
  const kept = list.faces.filter((x) => !x.kind);
  return { ...list, faces: kept, count: kept.length };
}

// 탭 떠나기 처리: 이 탭의 맨 바깥 요소에 붙인 ref 콜백이다. React 는 탭이 사라질 때
// (다른 탭으로 감, 로그아웃, 세션 끊김) 이 함수를 null 로 부른다. 그때 카메라를 끈다.
// 모듈 함수라서 다시 그릴 때마다 불리지 않는다 (붙을 때 한 번, 떨어질 때 한 번).
function leaveTab(node) {
  tabNode = node;
  if (node === null) {
    camera.stop();
    // 얼굴 만들기 상태 타이머도 멈춘다 (탭을 떠나면 더 묻지 않는다).
    stopBuildPoll();
    // 만드는 중인 예시 그림을 다시 묻는 타이머도 멈춘다.
    stopMakingPoll();
  }
}

function facePath(faceId) {
  return "/api/sim/faces/" + encodeURIComponent(faceId);
}

function treatmentPath(faceId, treatment) {
  return facePath(faceId) + "/treatments/" + encodeURIComponent(treatment);
}

export default function SimulatorTab({ strings, t, initialFaces, initialSelection, onFacesLoaded, onFaceChosen }) {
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
  // 얼굴 만들기 시작 팝업이 열려 있는지.
  const [popupOpen, setPopupOpen] = useState(false);
  // 얼굴 만들기 화면이 열려 있는지.
  const [builderOpen, setBuilderOpen] = useState(false);
  // 후보를 골라 저장한 뒤 보이는 안내 (한 번).
  const [builderPicked, setBuilderPicked] = useState(false);
  // 얼굴 만들기 버튼 (빌더를 닫으면 초점을 여기로 돌린다).
  const builderButtonRef = useRef(null);
  // 빌더가 열려 있는지의 최신 값 (늦게 온 답이 빌더가 열린 뒤 다시 묻기 타이머를 켜지 않게).
  const builderOpenRef = useRef(false);
  // 다시 묻기가 연달아 실패한 횟수 (여러 번 실패하면 멈춘다).
  const pollErrors = useRef(0);
  // 만드는 중인 시술을 열었을 때의 답 (기다림 화면에 쓴다). 그 밖에는 null.
  const [waitDetail, setWaitDetail] = useState(null);
  // 기다림 화면의 시술과 그때의 클릭 번호. 목록을 다시 물어 끝났으면 이 시술을 다시 연다.
  const waitingFor = useRef(null);
  // 얼굴 번호: 얼굴을 바꾸거나 지울 때마다 늘린다. 예전 얼굴의 늦은 답을 버린다.
  const faceTicket = useRef(0);
  // 얼굴 목록의 최신 값 (늦게 끝나는 처리 함수도 지금 목록을 보도록).
  const facesRef = useRef(initialFaces);
  // 고른 얼굴 id 의 최신 값 (타이머가 부르는 함수는 예전 그림의 faceId 를 볼 수 있어서).
  const faceIdRef = useRef(start ? start.faceId : null);
  // 만든 얼굴 지우기: 확인을 묻는 중인지, 지우는 중인지, 그 뒤의 안내 키 (지웠음 또는 오류).
  const [deleteAsk, setDeleteAsk] = useState(false);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteNote, setDeleteNote] = useState(null);
  // 지우기 버튼 (확인을 닫으면 초점을 여기로 돌린다).
  const deleteButtonRef = useRef(null);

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
      // 얼굴 만들기 팝업: 이번 로그인 세션에서 처음일 때만. 채팅 제안으로 열린 탭에서는 띄우지 않는다.
      if (!start && !popupSeen()) {
        setPopupOpen(true);
      }
    } else if (res.ok && res.data && res.data.safety_path === true) {
      // 채팅에서 안전 경로가 켜진 뒤: 앱이 기억한 목록에 만든 얼굴 카드가 남아 있을 수 있다. 바로 뺀다.
      hideNonSampleFaces();
    }
  }

  // 얼굴 목록을 바꾼다: 화면, 최신 값(ref), 앱이 기억하는 목록을 함께 맞춘다.
  function putFaces(list) {
    facesRef.current = list;
    setFaces(list);
    if (onFacesLoaded) {
      onFacesLoaded(list);
    }
  }

  // 앱에 지금 쓰는 얼굴을 알린다 (채팅의 그림 제안이 이 얼굴로 열린다).
  function reportFace(id) {
    if (onFaceChosen) {
      onFaceChosen(id);
    }
  }

  // 고른 얼굴을 비운다 (지운 만든 얼굴, 안전 경로에서 숨긴 얼굴). 그림과 타이머도 함께 치운다.
  function clearFace() {
    stopBlink();
    stopMakingPoll();
    faceTicket.current++;
    latest.current++;
    waitingFor.current = null;
    faceIdRef.current = null;
    setFaceId(null);
    setTreatments(null);
    setFaceStatus("idle");
    setSelected(null);
    setDetail(null);
    setWaitDetail(null);
    setDetailStatus("idle");
    setReasonFor(null);
    releaseLinks(shownLinks.current);
    shownLinks.current = [];
    reportFace(null);
  }

  // 안전 경로: 만든 얼굴과 실제 인물 얼굴 카드를 목록에서 바로 뺀다 (백엔드도 목록에서 숨긴다).
  function hideNonSampleFaces() {
    const kept = sampleFacesOnly(facesRef.current);
    if (kept === facesRef.current) return;
    putFaces(kept);
    const id = faceIdRef.current;
    if (id && kept && kept.faces && !kept.faces.some((x) => x.face_id === id)) {
      clearFace();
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

  // 팝업의 답: "build" 면 빌더를 연다. 다른 답은 팝업만 닫는다 (BuilderPopup 이 "봤음" 을 적는다).
  function answerPopup(choice) {
    setPopupOpen(false);
    if (choice === "build") {
      openBuilder();
    }
  }

  // 얼굴 만들기 열기 (팝업의 버튼, 얼굴 고르기 옆 버튼).
  function openBuilder() {
    stopBlink();
    // 빌더가 열리면 시술 목록이 가려진다: 만드는 중 새로 묻기도 멈춘다 (닫으면 다시 켠다).
    stopMakingPoll();
    // 진행 중인 시술/얼굴 답은 버린다 (빌더가 열린 뒤 도착해도 타이머나 화면을 바꾸지 않게).
    latest.current++;
    builderOpenRef.current = true;
    setDeleteAsk(false);
    // 예전 "지웠어요" 안내는 치운다 (새로 만든 얼굴의 "저장했어요" 와 같이 보이지 않게).
    setDeleteNote(null);
    setBuilderPicked(false);
    setBuilderOpen(true);
  }

  // 얼굴 만들기 닫기: 상태 타이머를 멈추고 화면을 없앤 뒤, 초점을 여는 버튼으로 돌린다.
  function closeBuilder() {
    stopBuildPoll();
    builderOpenRef.current = false;
    flushSync(() => setBuilderOpen(false));
    if (builderButtonRef.current) {
      builderButtonRef.current.focus();
    }
    // 빌더를 여는 바람에 버린 불러오기가 있었으면 "불러오는 중" 에 멈춰 있지 않게 비운다.
    if (detailStatus === "loading") {
      setSelected(null);
      setDetailStatus("idle");
    }
    // 시술 목록이 다시 보인다: 만드는 중인 것이 있으면 다시 묻기 시작.
    if (faceId && treatments) {
      watchMaking(faceId, treatments);
    }
  }

  // 빌더가 403 안전 경로를 받았다: 탭 전체를 안전 경로로 (빌더, 팝업, 버튼이 모두 사라진다).
  function builderSafetyPath() {
    stopBuildPoll();
    enterSafetyPath(null);
  }

  // 후보를 골랐다: 빌더를 닫고 얼굴 목록을 다시 읽는다 (만든 얼굴이 목록에 들어온다).
  async function builderPickedFace() {
    stopBuildPoll();
    builderOpenRef.current = false;
    setBuilderOpen(false);
    setDeleteNote(null);
    setBuilderPicked(true);
    try {
      const list = await loadFaces();
      putFaces(list);
      setFacesStatus("ok");
      // 바꾸기로 예전 만든 얼굴이 사라졌으면 그 얼굴 고르기를 비운다.
      const id = faceIdRef.current;
      if (id && list && list.faces && !list.faces.some((x) => x.face_id === id)) {
        clearFace();
      } else if (faceId && treatments) {
        watchMaking(faceId, treatments);
      }
    } catch {
      setFacesStatus("error");
    }
  }

  // --- 만든 얼굴 지우기 (확인을 받은 뒤에만) --------------------------------------------
  function askDelete() {
    setDeleteNote(null);
    setDeleteAsk(true);
  }

  // 그대로 두기: 확인을 닫고 초점을 지우기 버튼으로 돌린다.
  function keepBuiltFace() {
    flushSync(() => setDeleteAsk(false));
    if (deleteButtonRef.current) {
      deleteButtonRef.current.focus();
    }
  }

  // 지우기 확인: 만든 얼굴과 그 예시 그림을 모두 지우고, 목록을 다시 읽는다.
  async function confirmDelete() {
    // 지우는 동안에는 이 얼굴의 상태를 더 묻지 않는다 (백엔드가 만들던 그림을 멈추느라 몇 초 걸릴 수 있다).
    stopMakingPoll();
    setDeleteNote(null);
    setDeleteBusy(true);
    const res = await deleteBuiltFace();
    setDeleteBusy(false);
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) {
        enterSafetyPath(null);
        return;
      }
      // 예: 지금은 바꾸거나 지울 수 없어요 (error.E_BUILT_FACE_BUSY). 확인 상자는 남겨 두고, 다시 묻기를 켠다.
      setDeleteNote(res.error || "tab.load_error");
      if (faceIdRef.current && treatments) {
        watchMaking(faceIdRef.current, treatments);
      }
      return;
    }
    setDeleteAsk(false);
    setBuilderPicked(false);
    const current = facesRef.current && facesRef.current.faces ? facesRef.current.faces : [];
    // 지운 얼굴을 보고 있었으면 고르기, 그림, 타이머를 모두 치운다.
    if (current.some((x) => x.kind === BUILT_KIND && x.face_id === faceIdRef.current)) {
      clearFace();
    }
    setDeleteNote("builder.deleted");
    try {
      putFaces(await loadFaces());
      setFacesStatus("ok");
    } catch {
      // 목록을 못 읽으면 이 화면에서만 만든 얼굴 카드를 뺀다.
      putFaces({ ...facesRef.current, faces: current.filter((x) => x.kind !== BUILT_KIND) });
    }
  }

  // Switch the whole tab to the safety path: forget any detail and free its images.
  function enterSafetyPath(noticeKey) {
    // 번갈아 보기 타이머를 먼저 멈춘다 (안전 경로에는 상자가 없다).
    stopBlink();
    // 얼굴 만들기: 상태 타이머를 멈추고, 빌더와 팝업을 바로 닫는다.
    stopBuildPoll();
    builderOpenRef.current = false;
    setBuilderOpen(false);
    setPopupOpen(false);
    setBuilderPicked(false);
    // 안전 경로에는 사진 기능이 없다: 카메라를 끄고 패널을 닫는다.
    camera.stop();
    setUploadOpen(false);
    // 만든 얼굴: 다시 묻기를 멈추고, 기다림 화면과 지우기 확인을 닫고, 카드를 목록에서 바로 뺀다.
    stopMakingPoll();
    waitingFor.current = null;
    setWaitDetail(null);
    setDeleteAsk(false);
    hideNonSampleFaces();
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
      putFaces(list);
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
    // 만든 얼굴에 만드는 중인 시술이 있으면 몇 초마다 다시 묻는다.
    watchMaking(id, res.data.treatments || []);
    return res.data.treatments || [];
  }

  // 만드는 중인 시술이 있으면 다시 묻기 타이머를 켠다 (없으면 멈춘다). 탭 요소가 사라지면 스스로 멈춘다.
  function watchMaking(id, list) {
    // 빌더가 열려 있으면 (시술 목록이 가려짐) 켜지 않는다. 닫을 때 closeBuilder 가 다시 켠다.
    if (builderOpenRef.current || !list.some((x) => x.state === "making")) {
      stopMakingPoll();
      return;
    }
    pollErrors.current = 0;
    const myFace = faceTicket.current;
    startMakingPoll(tabNode, () => refreshMaking(myFace, id));
  }

  // 타이머가 한 번 부른다: 얼굴의 시술 목록을 다시 묻고 칩 상태를 바꾼다.
  // 기다림 화면의 시술이 끝났으면 그 시술을 다시 연다. 만드는 중인 것이 남았으면 true (계속 묻기).
  async function refreshMaking(myFace, id) {
    if (myFace !== faceTicket.current) return false;
    const res = await requestJson(facePath(id));
    if (myFace !== faceTicket.current) return false;
    if (!res.ok) {
      if (res.error === SAFETY_ERROR) {
        enterSafetyPath(null);
        return false;
      }
      // 얼굴이 없어짐 (지움, 바꿈) 이면 멈추고, 잠깐의 실패면 다음에 다시 묻는다.
      // 연달아 MAX_POLL_ERRORS 번 실패하면 멈춘다 (얼굴을 다시 고르거나 시술을 누르면 다시 켜진다).
      pollErrors.current++;
      return res.status !== 404 && pollErrors.current < MAX_POLL_ERRORS;
    }
    pollErrors.current = 0;
    if (res.data.safety_path) {
      enterSafetyPath(res.data.notice_key);
      return false;
    }
    const list = res.data.treatments || [];
    setTreatments(list);
    const waiting = waitingFor.current;
    if (waiting && waiting.ticket === latest.current) {
      const item = list.find((x) => x.treatment === waiting.treatment);
      if (item && item.state === "making") {
        // 아직 만드는 중: 기다림 화면의 줄 정보(멈춘 이유 등)만 새로 맞춘다.
        setWaitDetail((d) => (d ? { ...d, ...item } : d));
      } else if (item) {
        waitingFor.current = null;
        await reopenFinished(waiting.ticket, id, item);
      }
    }
    return list.some((x) => x.state === "making");
  }

  // 기다리던 시술이 끝났다: 준비됐으면 그림을 받아 비교 상자로, 아니면 중립 이유를 보인다.
  async function reopenFinished(ticket, id, item) {
    if (!canShow(item.state)) {
      setWaitDetail(null);
      setSelected(null);
      setDetailStatus("idle");
      setReasonFor(item.treatment);
      return;
    }
    const data = await requestDetail(ticket, id, item.treatment);
    if (!data) return;
    if (!canShow(data.state)) {
      showNotReady(ticket, id, data);
      return;
    }
    const loaded = await preloadTreatmentImages(data);
    await showDetail(ticket, id, item.treatment, data, loaded);
  }

  // 상세가 왔는데 아직 그림이 없다 (만든 얼굴): 만드는 중이면 기다림 화면, 그 밖에는 중립 이유.
  // 이 상세 요청이 그 시술을 기다림 줄 맨 앞으로 옮겼다 (백엔드 bump).
  function showNotReady(ticket, id, data) {
    if (ticket !== latest.current) return;
    releaseLinks(shownLinks.current);
    shownLinks.current = [];
    setDetail(null);
    // 목록의 칩도 이 답의 상태로 맞춘다.
    setTreatments((list) =>
      list
        ? list.map((x) =>
            x.treatment === data.treatment
              ? { ...x, state: data.state, state_key: data.state_key, reason_key: data.reason_key }
              : x
          )
        : list
    );
    if (data.state === "making") {
      waitingFor.current = { treatment: data.treatment, ticket };
      setWaitDetail(data);
      setDetailStatus("ok");
      watchMaking(id, [data]);
      return;
    }
    waitingFor.current = null;
    setWaitDetail(null);
    setSelected(null);
    setDetailStatus("idle");
    setReasonFor(data.treatment);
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
    setWaitDetail(null);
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
    // 만든 얼굴이면 준비됨(ready)도 열고, 만드는 중(making)은 기다림 화면으로 연다.
    if (!item || !canOpen(item.state)) {
      // Not shown on this face after all: show the neutral reason like a click would.
      setSelected(null);
      setDetailStatus("idle");
      setReasonFor(item ? item.treatment : null);
      return;
    }
    const data = await requestDetail(ticket, id, treatment);
    if (!data) return;
    if (!canShow(data.state)) {
      showNotReady(ticket, id, data);
      return;
    }
    // Load both views' images now, so the switcher swaps them at once.
    const loaded = await preloadTreatmentImages(data);
    await showDetail(ticket, id, treatment, data, loaded);
  }

  // Face click: load the treatment list for that face.
  async function pickFace(id) {
    // 다른 얼굴: 번갈아 보기 타이머를 먼저 멈춘다.
    stopBlink();
    // 얼굴을 고르면 얼굴 만들기 화면은 닫는다 (그 얼굴의 시술 목록이 보이게).
    stopBuildPoll();
    builderOpenRef.current = false;
    setBuilderOpen(false);
    // 예전 얼굴의 만드는 중 새로 묻기를 멈추고 기다림 화면을 치운다.
    stopMakingPoll();
    faceTicket.current++;
    waitingFor.current = null;
    setWaitDetail(null);
    setDeleteNote(null);
    reportFace(id);
    const ticket = ++latest.current;
    faceIdRef.current = id;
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
    // 다른 시술을 누르면 예전 기다림 화면은 잊는다 (다시 묻기 타이머는 목록 칩 때문에 계속 돈다).
    waitingFor.current = null;
    setWaitDetail(null);
    if (!canOpen(item.state)) {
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
    // 만든 얼굴: 아직 그림이 없으면 (만드는 중) 기다림 화면. 이 요청이 그 시술을 줄 맨 앞으로 옮겼다.
    if (!canShow(data.state)) {
      showNotReady(ticket, faceId, data);
      return;
    }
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

  const allFaces = faces && faces.faces ? faces.faces : [];
  // 모르면 숨긴다: 시작 확인이 "안전 경로 아님"(safety_path false) 을 확인하기 전에는 (그리고 안전 경로에서는)
  // kind 가 있는 항목(만든 얼굴, 실제 인물 얼굴)을 그리지 않는다. 앱이 기억한 목록에 만든 얼굴 카드가 남아 있어도
  // 채팅이 안전 경로로 바꾼 뒤 처음 탭을 열 때 한순간도 보이지 않게. 확인이 실패하면 계속 숨긴다.
  const kindsShown = uploadAllowed && !safetyNotice;
  const faceList = kindsShown ? allFaces : allFaces.filter((x) => !x.kind);
  // 고른 얼굴에 있는 보기 목록. 샘플 얼굴 항목에는 views 가 없으니 정면과 측면 둘 다로 본다.
  const faceItem = faceList.find((x) => x.face_id === faceId);
  const faceViews = faceItem && Array.isArray(faceItem.views) && faceItem.views.length > 0 ? faceItem.views : VIEWS;
  // 고른 보기가 이 얼굴에 없으면 (예: 정면 사진만 있는 얼굴) 정면을 보인다.
  const shownView = faceViews.includes(view) ? view : "front";
  // 누를 수 있는 시술이 하나라도 있는지 (샘플 available, 만든 얼굴 ready / making).
  const anyAvailable = !!treatments && treatments.some((x) => canOpen(x.state));
  // 만든 얼굴이 목록에 있는지 (지우기 버튼).
  const hasBuiltFace = faceList.some((x) => x.kind === BUILT_KIND);
  // 업로드 카드: 안전 경로가 아니라고 확인됐고, 탭이 안전 경로로 바뀌지 않았을 때만.
  const showUpload = uploadAllowed && !safetyNotice;
  // 얼굴 만들기 (팝업, 버튼, 빌더 화면): 업로드 카드와 같은 조건.
  const showBuilder = uploadAllowed && !safetyNotice;
  // On the safety path nothing below the face list is shown except the notice.
  // 빌더가 열려 있는 동안에는 시술 목록과 그림 자리에 빌더가 온다.
  const showTreatments = !safetyNotice && !(showBuilder && builderOpen);
  // 얼굴 고르기 제목 옆의 얼굴 만들기 버튼 (카드가 아니다: 업로드 카드는 언제나 맨 끝 카드).
  // 만든 얼굴이 있으면 그 옆에 지우기 버튼 (빌더가 열려 있는 동안은 숨긴다).
  const builderButton = showBuilder ? (
    <div className="flex flex-wrap gap-2">
      {hasBuiltFace && !builderOpen ? (
        <button
          ref={deleteButtonRef}
          type="button"
          onClick={askDelete}
          disabled={deleteBusy}
          aria-expanded={deleteAsk}
          data-built-delete
          className="rounded-lg border border-line-strong bg-surface px-3 py-1.5 text-sm font-medium text-fg shadow-sm hover:bg-raised disabled:cursor-not-allowed disabled:opacity-60"
        >
          {t("builder.delete")}
        </button>
      ) : null}
      <button
        ref={builderButtonRef}
        type="button"
        onClick={openBuilder}
        aria-expanded={builderOpen}
        data-builder-open
        className="rounded-lg border border-accent bg-surface px-3 py-1.5 text-sm font-medium text-accent shadow-sm hover:bg-accent-soft"
      >
        {t("builder.open")}
      </button>
    </div>
  ) : null;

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
          extra={builderButton}
        />
      )}
      {/* 만든 얼굴 지우기 확인: 확인해야만 지운다 (되돌릴 수 없다는 말도 함께). */}
      {showBuilder && hasBuiltFace && deleteAsk && (
        <div className="mb-4 max-w-xl rounded-lg border border-line-strong bg-surface p-3" role="alertdialog" aria-labelledby="built-delete-confirm" data-built-delete-confirm>
          <p id="built-delete-confirm" className="text-sm">
            {t("builder.confirm.delete")}
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={deleteBusy}
              onClick={confirmDelete}
              data-confirm="delete"
              className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-on-accent shadow-sm hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-60"
            >
              {t("builder.confirm.delete_yes")}
            </button>
            <button
              type="button"
              onClick={keepBuiltFace}
              data-confirm="keep"
              className="rounded-lg border border-line-strong bg-surface px-4 py-2 text-sm font-medium text-fg shadow-sm hover:bg-raised"
            >
              {t("builder.confirm.keep")}
            </button>
          </div>
          {deleteBusy ? (
            <p className="mt-2 text-sm text-muted" role="status" data-built-deleting>
              {t("builder.deleting")}
            </p>
          ) : null}
          {deleteNote && deleteNote !== "builder.deleted" ? (
            <p className="mt-2 text-sm text-danger" role="alert">
              {t(deleteNote)}
            </p>
          ) : null}
        </div>
      )}
      {showBuilder && deleteNote === "builder.deleted" && (
        <p className="mb-4 text-sm text-fg" role="status" data-built-deleted>
          {t("builder.deleted")}
        </p>
      )}
      {showUpload && uploadOpen && <UploadPanel t={t} onClose={closeUpload} onSafetyPath={uploadSafetyPath} />}
      {showBuilder && popupOpen && <BuilderPopup t={t} onAnswer={answerPopup} />}
      {showBuilder && builderPicked && !builderOpen && (
        <p className="mb-4 text-sm text-fg" role="status" data-builder-picked>
          {t("builder.picked")}
        </p>
      )}
      {showBuilder && builderOpen && (
        <FaceBuilder
          strings={strings}
          t={t}
          onClose={closeBuilder}
          onSafetyPath={builderSafetyPath}
          onPicked={builderPickedFace}
        />
      )}

      {faceList.length > 0 && !faceId && !(showBuilder && builderOpen) && <p className="mb-4 text-sm text-muted">{t("tab.choose_face_first")}</p>}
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
      {/* 만든 얼굴의 만드는 중인 시술: 그림 대신 기다림 화면 (대략의 시간과 함께). */}
      {showTreatments && selected && waitDetail && !detail && <WaitingView t={t} detail={waitDetail} />}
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
