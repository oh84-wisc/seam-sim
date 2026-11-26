// 로고 J: 홈질(러닝 스티치)처럼 두 줄이 엇갈린다. 하나는 실선, 하나는 점선.
// - 색은 currentColor 라서 글자색(테마 색)을 그대로 따른다 -> 다크 모드에서도 보인다.
// - 그림은 aria-hidden: 화면 읽기 프로그램은 옆에 있는 제목 글을 읽는다.
// - 얼굴, 메스, 전후 사진 같은 그림은 넣지 않는다 (ADR 0018).
// web/public/favicon.svg 도 같은 그림이다 (색만 고정).
export default function Logo({ size = 28, className = "" }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      stroke="currentColor"
      strokeWidth={3}
      strokeLinecap="round"
      aria-hidden="true"
      focusable="false"
      className={className}
    >
      {/* 실선: 왼쪽 아래에서 오른쪽 위로 */}
      <path d="M4 22 L28 10" />
      {/* 점선: 왼쪽 위에서 오른쪽 아래로, 실선과 가운데에서 엇갈린다 */}
      <path d="M4 10 L28 22" strokeDasharray="4 4" />
    </svg>
  );
}
