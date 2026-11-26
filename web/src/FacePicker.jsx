// Face picker: one card per face, in the order the backend sends (sample, real, built).
// A sample face (and any other non-real item) is drawn exactly as before: an AI-generated
// thumbnail with a baked label strip and the "AI-generated face" line under it.
// A real face (kind "real", ADR 0017) shows its numbered name (name_key with {number}, never a
// person's name or the face id) and the badge from badge_key. The badge is a safety text:
// data-safety-text marks it, its style is fixed per theme, and it never gets motion or opacity.
// Motion (only with motion allowed, sample cards only): the cards come in one after another
// (stagger, index in --stagger-i) and a card tilts and lifts a little on hover. Only the card's
// translate/rotate change; the image and its label stay exactly the same.
// Upload placeholder (ADR 0017): with showUpload, one more card comes LAST, after every item
// from the backend: "upload.card" with the "upload.badge" safety badge. It opens the upload panel
// (onOpenUpload). The tab hides it on the safety path. It has no motion classes, like the real card.
// extra (optional): one element the tab puts beside the heading, above the card list (the face
// builder's open button). It is never a card, so the upload card stays the last card.
// Named item (any non-real item that carries its own name_key, e.g. the face made in the face
// builder, ADR 0015/0016): drawn like a sample card (thumbnail with its baked label strip, the
// "AI-generated face" line), but its alt text and name come from name_key, with no number.
// The card is chosen from the item's data only (name_key), so this file has no special case by id.

// 모든 카드가 같이 쓰는 모양 (테두리, 배경, 잠김 표시).
const CARD_BASE =
  "rounded-xl border-2 bg-surface p-1.5 text-xs shadow-card disabled:cursor-not-allowed disabled:opacity-40 ";
// 샘플 얼굴 카드만 쓰는 움직임 (움직임 허용일 때만).
const CARD_MOTION =
  "motion-safe:animate-stagger-item motion-safe:transition-transform motion-safe:duration-200 " +
  "motion-safe:hover:-translate-y-1 motion-safe:hover:-rotate-1 motion-safe:disabled:hover:translate-y-0 motion-safe:disabled:hover:rotate-0 ";
// 실제 인물 배지: 안전 문구라서 색은 테마마다 고정, 움직임/흐림 클래스는 절대 붙이지 않는다.
// break-keep: 좁은 화면에서 줄이 바뀌어도 낱말 가운데("동/의")에서 끊기지 않게 한다.
const REAL_BADGE_CLASS =
  "mt-1 block break-keep rounded bg-safety-strong px-1.5 py-0.5 text-center text-xs font-semibold text-on-safety-strong";

function pickedClass(picked) {
  return picked ? "border-accent ring-2 ring-accent/30" : "border-transparent hover:border-line-strong";
}

export default function FacePicker({ t, faces, selectedId, locked, onPick, showUpload, onOpenUpload, uploadCardRef, extra }) {
  return (
    <section className="mb-4">
      {/* 제목 줄. extra 는 부모가 넘긴 버튼 자리 (제목 옆, 카드 목록 위): 카드 순서에 끼지 않는다. */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold tracking-tight">
          {t("tab.face_picker")}{" "}
          <span className="text-sm font-normal text-muted">{t("tab.face_count", { count: faces.length })}</span>
        </h2>
        {extra || null}
      </div>
      <div className="grid grid-cols-3 gap-3 sm:grid-cols-5">
        {/* 백엔드가 준 순서 그대로 그린다 (샘플 -> 실제 인물 -> 만든 얼굴). 순서를 바꾸지 않는다. */}
        {faces.map((face, index) => {
          const picked = face.face_id === selectedId;
          if (face.kind === "real") {
            return <RealFaceCard key={face.face_id} t={t} face={face} picked={picked} locked={locked} onPick={onPick} />;
          }
          if (face.name_key) {
            return (
              <NamedFaceCard key={face.face_id} t={t} face={face} index={index} picked={picked} locked={locked} onPick={onPick} />
            );
          }
          return (
            <button
              key={face.face_id}
              type="button"
              disabled={locked}
              onClick={() => onPick(face.face_id)}
              aria-pressed={picked}
              style={{ "--stagger-i": index }}
              className={CARD_BASE + CARD_MOTION + pickedClass(picked)}
            >
              <img
                src={face.thumb}
                alt={t("tab.face_alt", { number: face.number })}
                className="w-full rounded-lg"
                draggable="false"
              />
              <span className="mt-1 block text-muted">{t("tab.face_thumb_label")}</span>
            </button>
          );
        })}
        {/* 내 사진으로 보기 카드는 언제나 맨 끝 (백엔드가 준 모든 얼굴 다음). 안전 경로에서는 보이지 않는다. */}
        {showUpload && <UploadCard t={t} locked={locked} onOpen={onOpenUpload} cardRef={uploadCardRef} />}
      </div>
    </section>
  );
}

// 실제 인물 얼굴 카드: 번호 이름("실제 인물 1")과 배지("실제 사진 · 본인 동의").
// 배지는 버튼 밖에 둔다: 버튼이 잠겨서 흐려지거나 움직여도 배지는 언제나 또렷하게 그대로 있다.
// 이 카드에는 움직임 클래스를 쓰지 않는다 (배지를 품은 카드가 기울거나 날아오지 않게).
function RealFaceCard({ t, face, picked, locked, onPick }) {
  // 번호 이름: name_key 의 {number} 자리에 번호를 넣는다. face_id 는 글자로 보이지 않는다.
  const name = t(face.name_key, { number: face.number });
  // 배지와 버튼을 잇는 id (화면에 보이는 글이 아니다).
  const badgeId = "face-badge-" + face.face_id;
  return (
    <div data-face-kind="real">
      <button
        type="button"
        disabled={locked}
        onClick={() => onPick(face.face_id)}
        aria-pressed={picked}
        aria-describedby={badgeId}
        className={"w-full " + CARD_BASE + pickedClass(picked)}
      >
        <img src={face.thumb} alt={name} className="w-full rounded-lg" draggable="false" />
        <span className="mt-1 block font-medium text-fg">{name}</span>
      </button>
      <span id={badgeId} data-safety-text data-badge="real" className={REAL_BADGE_CLASS}>
        {t(face.badge_key)}
      </span>
    </div>
  );
}

// 이름이 있는 AI 얼굴 카드 (예: 얼굴 만들기로 만든 얼굴 "내가 만든 얼굴").
// 샘플 카드와 모양이 같고 (라벨 띠가 구워진 썸네일, "AI로 생성한 얼굴" 줄), 이름과 대체 글은 name_key 에서 온다.
// 번호는 쓰지 않는다 (하나뿐인 얼굴이라). 어떤 카드로 그릴지는 항목의 데이터(name_key)로만 정한다.
function NamedFaceCard({ t, face, index, picked, locked, onPick }) {
  const name = t(face.name_key);
  return (
    <button
      type="button"
      disabled={locked}
      onClick={() => onPick(face.face_id)}
      aria-pressed={picked}
      data-face-kind={face.kind || "named"}
      style={{ "--stagger-i": index }}
      className={CARD_BASE + CARD_MOTION + pickedClass(picked)}
    >
      <img src={face.thumb} alt={name} className="w-full rounded-lg" draggable="false" />
      <span className="mt-1 block break-keep font-medium text-fg">{name}</span>
      <span className="block text-muted">{t("tab.face_thumb_label")}</span>
    </button>
  );
}

// 내 사진으로 보기 카드 (준비 중). 누르면 업로드 패널(대화 상자)이 열린다.
// 배지("준비 중")는 안전 문구: 버튼 밖에 두고, data-safety-text 로 표시하고, 움직임/흐림을 쓰지 않는다.
// 패널을 닫으면 초점이 이 버튼으로 돌아온다 (cardRef 로 부모가 버튼을 안다).
function UploadCard({ t, locked, onOpen, cardRef }) {
  const badgeId = "upload-card-badge";
  return (
    <div data-upload-card>
      <button
        ref={cardRef}
        type="button"
        disabled={locked}
        onClick={onOpen}
        aria-haspopup="dialog"
        aria-describedby={badgeId}
        className={"w-full " + CARD_BASE + "border-dashed border-line-strong hover:border-accent"}
      >
        {/* 사진 자리: 그림 대신 단순한 카메라 모양 (꾸밈이라 읽지 않는다) */}
        <span className="flex aspect-square w-full items-center justify-center rounded-lg bg-raised text-muted">
          <svg aria-hidden="true" viewBox="0 0 24 24" className="h-8 w-8" fill="none" stroke="currentColor" strokeWidth="1.6">
            <path d="M4 8h3l2-2.5h6L17 8h3v11H4z" strokeLinejoin="round" />
            <circle cx="12" cy="13" r="3.5" />
          </svg>
        </span>
        <span className="mt-1 block break-keep font-medium text-fg">{t("upload.card")}</span>
      </button>
      <span id={badgeId} data-safety-text data-badge="upload" className={REAL_BADGE_CLASS}>
        {t("upload.badge")}
      </span>
    </div>
  );
}
