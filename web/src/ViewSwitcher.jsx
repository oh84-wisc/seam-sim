// View switcher: two buttons (front / profile). Only one is pressed at a time.
// The labels come from the strings file (view.front / view.profile).
// views: the views this face has (default both). A face may have a front view only (ADR 0017 §7):
// then 측면 stays in the same place and size but is disabled (disabled + aria-disabled), and the
// note view.profile_missing is shown under the buttons, linked to the button by aria-describedby.
const VIEW_KEYS = { front: "view.front", profile: "view.profile" };
export const VIEWS = ["front", "profile"];
// 측면이 없다는 설명 줄의 id (한 화면에 보기 버튼 묶음은 하나뿐이다).
const MISSING_NOTE_ID = "view-profile-missing-note";

export default function ViewSwitcher({ t, view, views, locked, onPick }) {
  // 이 얼굴에 있는 보기 목록. 없으면 (샘플 얼굴) 정면과 측면 둘 다 있다.
  const has = Array.isArray(views) && views.length > 0 ? views : VIEWS;
  const profileMissing = !has.includes("profile");
  return (
    <div className="mb-3">
      <div role="group" aria-label={t("view.switcher")} className="flex gap-2">
        {VIEWS.map((name) => {
          const pressed = name === view;
          // 이 얼굴에 없는 보기: 버튼은 같은 자리, 같은 크기로 두고 누를 수 없게만 한다.
          const missing = !has.includes(name);
          return (
            <button
              key={name}
              type="button"
              disabled={locked || missing}
              aria-disabled={missing ? "true" : undefined}
              aria-describedby={missing ? MISSING_NOTE_ID : undefined}
              aria-pressed={pressed}
              onClick={() => {
                // 없는 보기는 눌러도 아무 일도 없다 (disabled 가 빠져도 한 번 더 막는다).
                if (missing) return;
                onPick(name);
              }}
              className={
                "min-w-20 rounded-lg border px-4 py-1.5 text-sm shadow-sm disabled:cursor-not-allowed disabled:opacity-40 " +
                (pressed
                  ? "border-accent bg-accent font-semibold text-on-accent"
                  : "border-line-strong bg-surface text-fg hover:bg-raised")
              }
            >
              {t(VIEW_KEYS[name])}
            </button>
          );
        })}
      </div>
      {/* 정면 사진만 있는 얼굴: "이 얼굴은 정면 사진만 있어요" 를 버튼 아래에 짧게 보인다. */}
      {profileMissing ? (
        <p id={MISSING_NOTE_ID} className="mt-1 text-xs text-muted">
          {t("view.profile_missing")}
        </p>
      ) : null}
    </div>
  );
}
