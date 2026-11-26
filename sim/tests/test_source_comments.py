"""source_comments.strip_comments 테스트: 주석만 지우고 코드와 문자열은 그대로 둔다."""
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from source_comments import strip_comments


class StripCommentsTest(unittest.TestCase):
    def test_js_line_and_block_comments_go(self):
        src = "var a = 1; // 한글 주석\n/* 여러\n줄 주석 */ var b = 2;\n"
        out = strip_comments(src, ".js")
        self.assertNotIn("한글", out)
        self.assertNotIn("주석", out)
        self.assertIn("var a = 1;", out)
        self.assertIn("var b = 2;", out)
        self.assertEqual(out.count("\n"), src.count("\n"))   # 줄 수는 그대로

    def test_strings_stay_even_with_slashes(self):
        # 문자열 안의 한글과 // 는 주석이 아니다 -> 남아야 한글 금지 테스트가 잡는다
        src = 'var u = "http://127.0.0.1/a"; var t = "한글"; var s = `/* x */`;\n'
        out = strip_comments(src, ".jsx")
        self.assertIn("http://127.0.0.1/a", out)
        self.assertIn("한글", out)
        self.assertIn("`/* x */`", out)

    def test_jsx_comment_and_html_comment(self):
        self.assertNotIn("주석", strip_comments("<div>{/* 주석 */}</div>\n", ".jsx"))
        out = strip_comments("<p>ok</p>\n<!-- 한글\n주석 -->\n<p>x</p>\n", ".html")
        self.assertNotIn("주석", out)
        self.assertIn("<p>x</p>", out)
        self.assertEqual(out.count("\n"), 4)

    def test_css_block_comment(self):
        out = strip_comments("a { color: red; } /* 빨강 */\n", ".css")
        self.assertNotIn("빨강", out)
        self.assertIn("color: red;", out)

    def test_escaped_quote_does_not_end_string(self):
        out = strip_comments('var s = "a\\"b // 한글"; // 주석\n', ".js")
        self.assertIn("한글", out)
        self.assertNotIn("주석", out)


if __name__ == "__main__":
    unittest.main()
