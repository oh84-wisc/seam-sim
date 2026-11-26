"""소스 파일에서 주석만 빼는 작은 도우미 (한글 금지 테스트용).

화면에 보이는 글은 모두 strings.json 에서 와야 하므로 코드와 문자열에는 한글이 없어야 한다.
하지만 주석은 "핵심 코드에 한국어로 쉽게 주석을 단다" 규칙 때문에 한글을 써도 된다.
그래서 테스트는 이 함수로 주석을 지운 뒤에 한글을 찾는다.

지우는 주석:
- JS, JSX, CSS: // 한 줄 주석, /* 여러 줄 주석 */ (JSX 의 {/* ... */} 도 안쪽이 지워진다)
- HTML: <!-- 주석 -->
문자열 안 ('...', "...", `...`) 의 // 나 /* 는 주석이 아니므로 그대로 둔다 (예: "http://...").
CSS 에는 // 주석이 없지만, CSS 의 url(http://...) 은 보통 따옴표 안에 있으므로 함께 처리해도 된다.
"""


def strip_comments(text, suffix):
    """주석을 지운 글을 돌려준다. 줄 수는 그대로 둔다 (줄바꿈은 지우지 않는다).

    suffix: 파일 확장자 (".js", ".jsx", ".css", ".html" 등). ".html" 이면 <!-- --> 도 지운다.
    """
    if suffix == ".html":
        text = _strip_html_comments(text)
    return _strip_c_comments(text, line_comments=(suffix != ".css"))


def _strip_html_comments(text):
    # <!-- 부터 --> 까지를 지운다 (안의 줄바꿈은 남긴다)
    out, i = [], 0
    while True:
        start = text.find("<!--", i)
        if start < 0:
            out.append(text[i:])
            return "".join(out)
        end = text.find("-->", start + 4)
        end = len(text) if end < 0 else end + 3
        out.append(text[i:start])
        out.append("\n" * text.count("\n", start, end))
        i = end


def _strip_c_comments(text, line_comments=True):
    # 한 글자씩 보면서 문자열 안인지, 주석 안인지 기억한다
    out = []
    i, n = 0, len(text)
    quote = None          # 지금 열려 있는 따옴표 (', ", `) 또는 None
    while i < n:
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:       # 이스케이프된 글자는 그대로 넘긴다
                out.append(text[i + 1])
                i += 2
                continue
            if ch == quote or (ch == "\n" and quote != "`"):
                quote = None                   # 문자열 끝 (따옴표 문자열은 줄이 바뀌면 끝난 것으로 본다)
            i += 1
            continue
        two = text[i:i + 2]
        if two == "/*":
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append("\n" * text.count("\n", i, end))
            i = end
            continue
        if line_comments and two == "//":
            end = text.find("\n", i)
            i = n if end < 0 else end          # 줄바꿈은 남긴다
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        out.append(ch)
        i += 1
    return "".join(out)
