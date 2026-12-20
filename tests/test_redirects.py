import unittest
from unittest.mock import patch

from katala_web_research.redirects import FetchError, resolve


class RedirectTests(unittest.TestCase):
    base = "https://docs.python.org/ja/3/library/old.html"
    page = "<title>本物</title><nav>広告</nav><div role='main'><p>手順</p><div>例</div></div>"

    @patch("katala_web_research.redirects._get")
    def test_chain_and_extraction(self, get):
        get.side_effect = [
            (301, "../moved.html"),
            (200, """<noscript><meta content="0; URL='new.html#part'" http-equiv="REFRESH"></noscript>"""),
            (200, self.page),
        ]
        page = resolve(self.base)
        self.assertEqual(page.url, "https://docs.python.org/ja/3/new.html")
        self.assertEqual(page.title, "本物")
        self.assertEqual(page.content, "手順\n例")

    @patch("katala_web_research.redirects._get")
    def test_reject_before_fetch(self, get):
        for bad in (
            "http://docs.python.org/page",
            "//other.invalid",
            "https://user@docs.python.org/",
            "https://docs.python.org:444/",
            "#loop",
            "file:///tmp",
        ):
            for code in (301, 200):
                with self.subTest(target=bad, code=code):
                    get.reset_mock()
                    get.return_value = (
                        code,
                        bad if code == 301 else f'<meta http-equiv="refresh" content="0;url={bad}">',
                    )
                    with self.assertRaises(FetchError):
                        resolve(self.base)
                    get.assert_called_once()

    @patch("katala_web_research.redirects._get")
    def test_invalid_response(self, get):
        for code, body in ((404, self.page), (200, "<title>error</title>"), (302, "")):
            get.return_value = code, body
            with self.assertRaises(FetchError):
                resolve(self.base)

    @patch("katala_web_research.redirects._get")
    def test_untrusted_seed_and_limit(self, get):
        with self.assertRaises(FetchError):
            resolve("https://other.invalid/redirect")
        get.assert_not_called()
        get.side_effect = [(308, f"step-{n}.html") for n in range(6)]
        with self.assertRaisesRegex(FetchError, "too many"):
            resolve(self.base)
        self.assertEqual(get.call_count, 6)

    @patch("katala_web_research.redirects._get")
    def test_ambiguous_or_broken_meta_does_not_replace_content(self, get):
        for meta in (
            '<meta http-equiv="refresh" content="0">',
            '<meta http-equiv="refresh" content="0;url=first"><meta http-equiv="refresh" content="0;url=second">',
        ):
            get.return_value = (200, meta + self.page)
            with self.assertRaises(FetchError):
                resolve(self.base)
