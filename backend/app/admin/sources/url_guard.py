import ipaddress
import socket
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.admin.sources.config import (
    allowed_source_domains,
    max_html_bytes,
    url_timeout_seconds,
)
from app.admin.sources.schemas import SourceProblem

USER_AGENT = "ConnectHubBot/0.1 (pilot)"
MAX_REDIRECTS = 3
BLOCKED_MESSAGE = "Only official government domains can be submitted."


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").casefold()
    netloc = host
    if parts.port:
        netloc = f"{host}:{parts.port}"
    return urlunsplit((parts.scheme.casefold(), netloc, parts.path, parts.query, ""))


def validate_public_url(url: str) -> dict:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        raise SourceProblem(422, "invalid_url", "Enter a valid URL.")
    if not parts.scheme or not parts.hostname:
        raise SourceProblem(422, "invalid_url", "Enter a valid URL.")
    if parts.scheme.casefold() != "https":
        raise SourceProblem(422, "url_blocked", "Only HTTPS URLs can be submitted.")
    if parts.username or parts.password:
        raise SourceProblem(422, "url_blocked", BLOCKED_MESSAGE)
    if parts.port is not None and parts.port != 443:
        raise SourceProblem(422, "url_blocked", BLOCKED_MESSAGE)

    host = parts.hostname.casefold().rstrip(".")
    domains = allowed_source_domains()
    if not any(host == domain or host.endswith(f".{domain}") for domain in domains):
        raise SourceProblem(422, "url_blocked", BLOCKED_MESSAGE)

    return {"host": host, "url": normalize_url(url)}


def _unsafe_ip(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return True
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or str(ip) in {"169.254.169.254", "fd00:ec2::254"}
    )


def resolve_public_ips(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError):
        raise SourceProblem(422, "url_unreachable", "The source URL could not be reached.")
    addresses = list(
        dict.fromkeys(str(info[4][0]).strip("[]") for info in infos if info and info[4])
    )
    if not addresses or any(_unsafe_ip(address) for address in addresses):
        raise SourceProblem(422, "url_blocked", BLOCKED_MESSAGE)
    return addresses


def _pinned_url(url: str, address: str) -> str:
    parts = urlsplit(url)
    netloc = f"[{address}]" if ":" in address else address
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))


def fetch_url(url: str) -> dict:
    checked = validate_public_url(url)
    current_url = checked["url"]
    redirects = 0
    max_bytes = max_html_bytes()
    timeout = url_timeout_seconds()
    seen: set[str] = set()

    while redirects <= MAX_REDIRECTS:
        if current_url in seen:
            raise SourceProblem(422, "url_blocked", "The URL redirects in a loop.")
        seen.add(current_url)
        checked = validate_public_url(current_url)
        host = checked["host"]
        addresses = resolve_public_ips(host)
        address = addresses[0]
        pinned = _pinned_url(current_url, address)
        headers = {"User-Agent": USER_AGENT, "Host": host}
        extensions = {"sni_hostname": host}

        with httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            headers=headers,
        ) as client:
            with client.stream("GET", pinned, extensions=extensions) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location or redirects >= MAX_REDIRECTS:
                        raise SourceProblem(422, "url_blocked", "The URL redirects too many times.")
                    current_url = urljoin(current_url, location)
                    redirects += 1
                    continue

                if response.status_code != 200:
                    raise SourceProblem(422, "url_unreachable", "The source URL could not be reached.")

                content_type = response.headers.get("content-type", "").casefold()
                if "application/pdf" in content_type or urlsplit(current_url).path.casefold().endswith(".pdf"):
                    raise SourceProblem(422, "url_is_pdf", "Please upload PDF files instead of linking to them.")
                if "html" not in content_type and content_type:
                    raise SourceProblem(422, "url_not_html", "The URL did not return a webpage.")

                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise SourceProblem(422, "url_too_large", "The webpage is too large to register.")

                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise SourceProblem(422, "url_too_large", "The webpage is too large to register.")
                    chunks.append(chunk)

        encoding = response.encoding or "utf-8"
        html = b"".join(chunks).decode(encoding, errors="replace")
        resolved = resolve_public_ips(host)
        if address not in resolved:
            raise SourceProblem(422, "url_blocked", BLOCKED_MESSAGE)
        return {
            "url": normalize_url(current_url),
            "host": host,
            "content_type": content_type,
            "html": html,
        }

    raise SourceProblem(422, "url_blocked", "The URL redirects too many times.")
