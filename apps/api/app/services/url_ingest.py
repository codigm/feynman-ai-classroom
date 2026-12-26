"""SSRF-safe public web link fetcher and readable text extractor for RAG context grounding."""

import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

_MAX_BYTES = 1_500_000
_MAX_REDIRECTS = 3
_ALLOWED_CONTENT_TYPES = (
    "text/html",
    "text/plain",
    "text/markdown",
    "application/xhtml+xml",
)
_SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "aside"}
_BLOCK_TAGS = {
    "p",
    "div",
    "section",
    "article",
    "br",
    "li",
    "tr",
    "blockquote",
    "pre",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
}


class _ReadableTextExtractor(HTMLParser):
    """Lightweight stdlib HTML -> Markdown-ish text extractor."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self._out: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        t = tag.lower()
        if t in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if t == "title":
            self._in_title = True
        elif t in ("h1", "h2", "h3"):
            level = int(t[1])
            self._out.append("\n\n" + ("#" * level) + " ")
        elif t == "li":
            self._out.append("\n- ")
        elif t in _BLOCK_TAGS:
            self._out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if t == "title":
            self._in_title = False
        elif t in _BLOCK_TAGS and not self._skip_depth:
            self._out.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        self._out.append(data)

    def extracted_title(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.title_parts)).strip()

    def extracted_text(self) -> str:
        raw = "".join(self._out)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        compact: list[str] = []
        blank_run = 0
        for line in lines:
            if not line:
                blank_run += 1
                if blank_run <= 1:
                    compact.append("")
            else:
                blank_run = 0
                compact.append(line)
        return "\n".join(compact).strip()


def _assert_public_ip(ip_str: str) -> None:
    ip = ipaddress.ip_address(ip_str)
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise ValueError("Private, loopback, or reserved network URLs are blocked.")


def validate_public_http_url(url: str) -> str:
    """Ensure URL uses http/https and resolves strictly to public IP addresses (SSRF guard)."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only valid http:// or https:// URLs are allowed.")
    host = parsed.hostname
    lower_host = host.lower().rstrip(".")
    if lower_host in ("localhost", "localhost.localdomain") or lower_host.endswith(
        (".localhost", ".local")
    ):
        raise ValueError("Localhost URLs are blocked for security.")

    # Fast-path IP literals without touching DNS
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        _assert_public_ip(host)
        return cleaned

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname '{host}'.") from exc

    if not infos:
        raise ValueError(f"Hostname '{host}' did not resolve to any IP address.")

    for info in infos:
        _assert_public_ip(str(info[4][0]))

    return cleaned


async def fetch_and_extract_webpage(url: str) -> tuple[str, str]:
    """Safely fetch a public webpage and return (title, readable_markdown_text)."""
    current_url = validate_public_http_url(url)
    headers = {"User-Agent": "FeynmanAIClassroom/1.0 (+context-grounding)"}

    async with httpx.AsyncClient(timeout=10.0, follow_redirects=False, headers=headers) as client:
        response: httpx.Response | None = None
        for _ in range(_MAX_REDIRECTS + 1):
            async with client.stream("GET", current_url) as stream:
                if stream.status_code in (301, 302, 303, 307, 308):
                    location = stream.headers.get("location")
                    if not location:
                        raise ValueError("Redirect response missing Location header.")
                    next_url = urljoin(current_url, location)
                    current_url = validate_public_http_url(next_url)
                    continue
                if stream.status_code >= 400:
                    raise ValueError(f"Failed to fetch URL (HTTP {stream.status_code}).")
                content_type = (stream.headers.get("content-type") or "").split(";")[0].strip()
                if content_type and content_type.lower() not in _ALLOWED_CONTENT_TYPES:
                    raise ValueError(
                        f"Unsupported content type '{content_type}'. Use HTML, text, or Markdown."
                    )
                chunks: list[bytes] = []
                total = 0
                async for chunk in stream.aiter_bytes():
                    total += len(chunk)
                    if total > _MAX_BYTES:
                        break
                    chunks.append(chunk)
                raw_text = b"".join(chunks).decode(stream.encoding or "utf-8", errors="replace")
                response = stream
                break

        if response is None:
            raise ValueError("Too many redirects while fetching URL.")

    content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type in ("text/plain", "text/markdown"):
        text = raw_text.strip()
        title = urlparse(current_url).netloc or current_url
    else:
        parser = _ReadableTextExtractor()
        parser.feed(raw_text)
        title = parser.extracted_title() or urlparse(current_url).netloc or current_url
        text = parser.extracted_text()

    if len(text) < 20:
        raise ValueError("Page did not contain enough readable text to ground the classroom.")

    # Cap stored text cleanly so one huge doc page doesn't overwhelm chunking/embedding
    capped_text = f"Source: {current_url}\n\n{text[:40_000]}"
    return title[:180], capped_text
