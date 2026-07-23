"""Bounded public-web evidence collection for circuit research."""

from __future__ import annotations

import html
import ipaddress
import re
import socket
import subprocess
import urllib.parse
import urllib.request

MAX_PAGE = 120_000
USER_AGENT = "Mozilla/5.0"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Research URLs may not redirect; paste the final HTTPS URL")


def validate_public_url(value: str) -> str:
    parsed = urllib.parse.urlparse(value.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Only public HTTPS URLs are accepted")
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("Private, loopback, and local-network URLs are blocked")
    return parsed.geturl()


def html_to_text(content: str) -> str:
    content = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", content)
    content = re.sub(r"(?s)<[^>]+>", " ", content)
    return re.sub(r"\s+", " ", html.unescape(content)).strip()


def fetch_page(url: str) -> dict:
    url = validate_public_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    opener = urllib.request.build_opener(NoRedirect)
    with opener.open(request, timeout=15) as response:
        content_type = response.headers.get_content_type()
        if content_type not in {"text/html", "text/plain"}:
            raise ValueError(f"Unsupported research content type: {content_type}")
        raw = response.read(MAX_PAGE + 1)
    if len(raw) > MAX_PAGE:
        raw = raw[:MAX_PAGE]
    return {"url": url, "text": html_to_text(raw.decode("utf-8", errors="replace"))[:20_000]}


def search_web(query: str, limit: int = 5) -> list[dict]:
    """Use DuckDuckGo's HTML endpoint; return URLs/snippets, never implicit facts."""
    endpoint = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query[:300]})
    completed = subprocess.run(
        ["curl", "--silent", "--show-error", "--max-time", "15", "--max-filesize", str(MAX_PAGE),
         "--user-agent", USER_AGENT, endpoint],
        text=True, capture_output=True, timeout=20, check=True,
    )
    body = completed.stdout[:MAX_PAGE]
    links = re.findall(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', body, re.S)
    snippets = re.findall(r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', body, re.S)
    results = []
    for (href, title), snippet in zip(links, snippets):
        target = html.unescape(href)
        if target.startswith("//"):
            target = "https:" + target
        parsed = urllib.parse.urlparse(target)
        if parsed.netloc.endswith("duckduckgo.com"):
            target = urllib.parse.parse_qs(parsed.query).get("uddg", [target])[0]
        try:
            target = validate_public_url(target)
        except Exception:
            continue
        results.append({"url": target, "title": html_to_text(title), "snippet": html_to_text(snippet)})
        if len(results) >= limit:
            break
    return results
