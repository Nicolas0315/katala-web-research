"""Resolve Python documentation stubs without executing script or leaving docs.python.org."""

import re
from contextlib import closing
from urllib.parse import urldefrag, urljoin, urlsplit

from .http import DEFAULT_TIMEOUT_SECONDS, DEFAULT_USER_AGENT, MAX_PUBLIC_BODY_BYTES, FetchError, _PublicHTTPSConnection
from .models import PageSnapshot, utc_now_iso
from .text import SimpleHTMLTextExtractor

_HOST = "docs.python.org"
_REDIRECTS = {301, 302, 303, 307, 308}


class _Document(SimpleHTMLTextExtractor):
    def __init__(self) -> None:
        super().__init__()
        self.target = ""
        self.container = ""
        self.depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "meta" and (values.get("http-equiv") or "").lower() == "refresh":
            match = re.fullmatch(r"\s*\d+\s*;\s*url\s*=\s*(.+)", values.get("content") or "", re.I)
            if not match or self.target:
                raise FetchError("invalid or ambiguous refresh")
            self.target = match[1].strip().strip("'\"")
            if not self.target:
                raise FetchError("empty refresh")
        if not self.depth and (tag == "main" or values.get("role") == "main"):
            self.container = tag
        if tag == self.container:
            self.depth += 1
        if self.depth or tag == "title":
            super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self.depth or tag == "title":
            super().handle_endtag(tag)
        if self.depth and tag == self.container:
            self.depth -= 1
            if not self.depth:
                self.container = ""

    def handle_data(self, data: str) -> None:
        if self.depth or self._in_title:
            super().handle_data(data)


def _get(url: str) -> tuple[int, str]:
    parts = urlsplit(url)
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    with closing(_PublicHTTPSConnection(_HOST, timeout=DEFAULT_TIMEOUT_SECONDS)) as connection:
        connection.request("GET", path, headers={"User-Agent": DEFAULT_USER_AGENT})
        with connection.getresponse() as response:
            if response.status in _REDIRECTS:
                return response.status, response.getheader("Location") or ""
            if response.status != 200 or response.headers.get_content_type() != "text/html":
                raise FetchError(f"unexpected documentation response: {response.status}")
            body = response.read(MAX_PUBLIC_BODY_BYTES + 1)
            if len(body) > MAX_PUBLIC_BODY_BYTES:
                raise FetchError("documentation page exceeds size limit")
            return response.status, body.decode("utf-8")


def resolve(url: str) -> PageSnapshot:
    """Follow up to five validated redirects. Return the final URL and full main text."""
    visited: set[str] = set()
    for _ in range(6):
        url = urldefrag(url).url
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc.lower() != _HOST or url in visited:
            raise FetchError("unsafe or cyclic documentation redirect")
        visited.add(url)
        status, value = _get(url)
        if status in _REDIRECTS and value:
            url = urljoin(url, value)
            continue
        if status != 200:
            raise FetchError(f"unresolved documentation response: {status}")
        doc = _Document()
        doc.feed(value)
        doc.close()
        if doc.target:
            url = urljoin(url, doc.target)
            continue
        content = doc.content
        if not doc.title or not content or "You should have been redirected." in content[:100]:
            raise FetchError("incomplete documentation page")
        return PageSnapshot(url, doc.title, content, "official-docs", utc_now_iso(), 200, "text/html")
    raise FetchError("too many documentation redirects")
