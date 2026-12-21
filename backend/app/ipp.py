"""Sending a PDF to a printer over IPP (the Internet Printing Protocol, RFC 8011), for the labels of `spool_labels.py`.

Only what that needs: one Print-Job request with a PDF as the document, and the status code of the answer. A CUPS queue (such as the DYMO AirPrint server's)
takes it on its address, `http://host:port/printers/<name>`, the same address `ipptool` and `lp` use. Nothing is followed on a redirect, the answer is not
read further than its status, and a printer that does not answer ends the call within the timeout.
"""
import logging
import re
import struct
from urllib.parse import urlparse

import requests

log = logging.getLogger(__name__)
TIMEOUT = (5, 30)                       # connect, read: a printer that takes a long PDF in is slow, one that is off is not waited for
VERSION = b"\x01\x01"                   # IPP 1.1
PRINT_JOB = 0x0002
GET_PRINTER_ATTRIBUTES = 0x000B
OK_LIMIT = 0x0100                       # status codes below this are success (0x0000 ok, 0x0001 ok-ignored, 0x0002 ok-conflicting)
CHARSET, LANGUAGE, URI, NAME, MIME, KEYWORD, INTEGER = 0x47, 0x48, 0x45, 0x42, 0x49, 0x44, 0x21
BEG_COLLECTION, END_COLLECTION, MEMBER_NAME = 0x34, 0x37, 0x4A
MEDIA_TOLERANCE_MM = 1.0                # a queue says its label size in 1/100 mm, a design in tenths: within a millimetre is the same label
USER_NAME = "3D Print Pricing"


class PrinterError(Exception):
    """The printer could not be reached or refused the job. `reason` is a short word for the log and for the screen, never what the printer said."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _attribute(tag: int, name: str, value) -> bytes:
    body = struct.pack(">i", value) if tag == INTEGER else str(value).encode("utf-8")
    return struct.pack(">BH", tag, len(name)) + name.encode("ascii") + struct.pack(">H", len(body)) + body


def request_body(printer_uri: str, document: bytes, job_name: str, copies: int = 1) -> bytes:
    """The Print-Job request: the operation, its attributes, and the PDF after the end-of-attributes tag."""
    attributes = [_attribute(CHARSET, "attributes-charset", "utf-8"), _attribute(LANGUAGE, "attributes-natural-language", "en"),
                  _attribute(URI, "printer-uri", printer_uri), _attribute(NAME, "requesting-user-name", USER_NAME),
                  _attribute(NAME, "job-name", job_name[:120]), _attribute(MIME, "document-format", "application/pdf")]
    if copies > 1:
        attributes.append(_attribute(INTEGER, "copies", copies))
    return VERSION + struct.pack(">Hi", PRINT_JOB, 1) + b"\x01" + b"".join(attributes) + b"\x03" + document


def attributes_body(printer_uri: str) -> bytes:
    """The Get-Printer-Attributes request, asking only whether the queue is there (`printer-state`)."""
    attributes = [_attribute(CHARSET, "attributes-charset", "utf-8"), _attribute(LANGUAGE, "attributes-natural-language", "en"),
                  _attribute(URI, "printer-uri", printer_uri), _attribute(KEYWORD, "requested-attributes", "printer-state")]
    return VERSION + struct.pack(">Hi", GET_PRINTER_ATTRIBUTES, 1) + b"\x01" + b"".join(attributes) + b"\x03"


def media_body(printer_uri: str) -> bytes:
    """The Get-Printer-Attributes request for the label size the queue has selected (its default media)."""
    attributes = [_attribute(CHARSET, "attributes-charset", "utf-8"), _attribute(LANGUAGE, "attributes-natural-language", "en"), _attribute(URI, "printer-uri", printer_uri)]
    attributes += [_attribute(KEYWORD, "requested-attributes", "media-col-default"), _attribute(KEYWORD, "", "media-default"), _attribute(KEYWORD, "", "media-ready")]
    return VERSION + struct.pack(">Hi", GET_PRINTER_ATTRIBUTES, 1) + b"\x01" + b"".join(attributes) + b"\x03"


def parse_attributes(reply: bytes) -> list:
    """The attributes of an IPP answer as `(name, tag, value)` in order (a collection's members are named by their member name, its start and end are
    `("", BEG_COLLECTION, None)` and `("", END_COLLECTION, None)`). A further value of an attribute carries the name before it. Stops quietly at anything it does not understand."""
    found, i, name = [], 8, ""
    try:
        while i < len(reply) and reply[i] != 0x03:
            tag = reply[i]
            if tag <= 0x0F:                                               # a delimiter: the start of a group of attributes
                i += 1
                continue
            (n,) = struct.unpack(">H", reply[i + 1:i + 3])
            label = reply[i + 3:i + 3 + n].decode("utf-8", "replace")
            i += 3 + n
            (m,) = struct.unpack(">H", reply[i:i + 2])
            value = reply[i + 2:i + 2 + m]
            i += 2 + m
            if tag == MEMBER_NAME:
                name = value.decode("utf-8", "replace")
            elif tag in (BEG_COLLECTION, END_COLLECTION):
                found.append(("", tag, None))
            else:
                name = label or name
                found.append((name, tag, struct.unpack(">i", value)[0] if tag == INTEGER and len(value) == 4 else value.decode("utf-8", "replace")))
    except (struct.error, IndexError):
        pass
    return found


_NAME_SIZE = re.compile(r"_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)(mm|in)$")


def size_of_media_name(keyword: str) -> "tuple | None":
    """The size in mm in a self-describing media name (`om_25x54mm_25x54mm`, `na_index-4x6_4x6in`), or None when the name does not carry one."""
    found = _NAME_SIZE.search(keyword or "")
    if not found:
        return None
    k = 25.4 if found.group(3) == "in" else 1.0
    return (float(found.group(1)) * k, float(found.group(2)) * k)


def selected_size(reply: bytes) -> "tuple | None":
    """The label size, in mm, a queue has selected: the dimensions of its `media-col-default` when it gives them (1/100 mm), else the size in the name of its
    `media-default`. None when the queue does not say, which is not the same as a wrong label."""
    items = parse_attributes(reply)
    x = y = None
    for label, _, value in items:
        if label == "x-dimension" and isinstance(value, int):
            x = value
        elif label == "y-dimension" and isinstance(value, int):
            y = value
    if x and y:
        return (x / 100.0, y / 100.0)
    for label, _, value in items:
        if label == "media-default" and isinstance(value, str):
            return size_of_media_name(value)
    return None


def same_size(a: tuple, b: tuple) -> bool:
    """Whether two label sizes (width, height in mm) are the same label, whichever way up it lies."""
    straight = abs(a[0] - b[0]) <= MEDIA_TOLERANCE_MM and abs(a[1] - b[1]) <= MEDIA_TOLERANCE_MM
    turned = abs(a[0] - b[1]) <= MEDIA_TOLERANCE_MM and abs(a[1] - b[0]) <= MEDIA_TOLERANCE_MM
    return straight or turned


def media(url: str) -> "tuple | None":
    """The size in mm of the label that the queue at `url` has selected (see `selected_size`); raises PrinterError when it does not answer."""
    try:
        reply = requests.post(url, data=media_body(printer_uri(url)), headers={"Content-Type": "application/ipp"}, timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        log.warning("Label printer did not answer: %s", type(exc).__name__)
        raise PrinterError("unreachable") from None
    if reply.status_code != 200 or status(reply.content) >= OK_LIMIT:
        raise PrinterError("refused")
    return selected_size(reply.content)


def printer_uri(url: str) -> str:
    """The `ipp://` form of the address of a queue given as `http(s)://host:port/printers/<name>`."""
    parts = urlparse(url)
    return f"ipp://{parts.netloc}{parts.path}"


def status(reply: bytes) -> int:
    """The status code of an IPP answer; PrinterError when the bytes are not one."""
    if len(reply) < 8 or reply[:1] != b"\x01":
        raise PrinterError("bad_reply")
    return struct.unpack(">H", reply[2:4])[0]


def _send(url: str, body: bytes) -> None:
    """Posts one IPP request to the queue at `url` and checks the answer; raises PrinterError when the queue does not answer or does not accept it."""
    try:
        reply = requests.post(url, data=body, headers={"Content-Type": "application/ipp"}, timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        log.warning("Label printer did not answer: %s", type(exc).__name__)
        raise PrinterError("unreachable") from None
    if reply.status_code != 200:
        log.warning("Label printer answered HTTP %s", reply.status_code)
        raise PrinterError("http")
    code = status(reply.content)
    if code >= OK_LIMIT:
        log.warning("Label printer refused the request: IPP status 0x%04x", code)
        raise PrinterError("refused")


def print_pdf(url: str, document: bytes, job_name: str, copies: int = 1) -> None:
    """Sends the PDF as one job to the queue at `url` (`http://host:port/printers/<name>`); raises PrinterError when it is not accepted."""
    _send(url, request_body(printer_uri(url), document, job_name, copies))


def check(url: str) -> None:
    """Asks the queue at `url` whether it is there, without printing; raises PrinterError when it does not answer as a queue should."""
    _send(url, attributes_body(printer_uri(url)))
