"""Fetching a file an assistant points at by URL (a model it generated elsewhere, or a file ChatGPT hands over).

The address comes from a model and may come from text somebody else wrote, and the request leaves from inside the owner's network, so it is guarded:
https only, no address on this host or a private, link-local or otherwise special network (checked on what the name resolves to and again on the
address actually connected to, so a name that changes in between is caught), at most a few redirects, each checked the same way, and a size limit."""
import ipaddress
import socket
from urllib.parse import unquote, urljoin, urlsplit

import requests

from .mcp_bridge import ToolError

MAX_REDIRECTS = 3
TIMEOUT = (10, 30)


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _check(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ToolError("Only an https address can be fetched.")
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except (OSError, ValueError):
        raise ToolError("That address could not be found.") from None
    if not found or not all(_public(item[4][0]) for item in found):
        raise ToolError("That address is on a private network and is not fetched.")
    return url


def _peer(response) -> "str | None":
    try:
        return response.raw.connection.sock.getpeername()[0]
    except (AttributeError, OSError):
        return None


def fetch(url: str, limit: int) -> tuple[bytes, str]:
    """(the bytes, the file name the address ends in)."""
    for _ in range(MAX_REDIRECTS + 1):
        _check(url)
        try:
            with requests.get(url, stream=True, allow_redirects=False, timeout=TIMEOUT, headers={"User-Agent": "3DPrintPricing-MCP"}) as response:
                peer = _peer(response)
                if peer is not None and not _public(peer) and not requests.utils.get_environ_proxies(url):
                    raise ToolError("That address is on a private network and is not fetched.")
                if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("Location"):
                    url = urljoin(url, response.headers["Location"])
                    continue
                if response.status_code != 200:
                    raise ToolError(f"The address answered {response.status_code}.")
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data += chunk
                    if len(data) > limit:
                        raise ToolError(f"The file is larger than {limit // (1024 * 1024)} MB.")
                return bytes(data), unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        except requests.RequestException:
            raise ToolError("The file could not be fetched.") from None
    raise ToolError("Too many redirects.")
