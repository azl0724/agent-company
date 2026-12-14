"""Private, killable HTTP transport; receives operator configuration from its parent.

This file intentionally uses only the standard library so it runs with Python -I
from an installed wheel, without importing code from a bridge's working directory.
"""

from http.client import HTTPException
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_BYTES = 1_048_576
MAX_TRAILER_LINE = 65_536
MAX_TRAILER_FIELDS = 100
_TOKEN = rb"[!#$%&'*+\-.^_\x60|~0-9A-Za-z]+"
_QUOTED = rb'"(?:[\t\x20-\x21\x23-\x5b\x5d-\x7e\x80-\xff]|\\[\t\x20-\x7e\x80-\xff])*"'
_CHUNK_HEADER = re.compile(
    rb"([0-9A-Fa-f]+)(?:[ \t]*;[ \t]*" + _TOKEN
    + rb"(?:[ \t]*=[ \t]*(?:" + _TOKEN + rb"|" + _QUOTED + rb"))?)*"
)
_TRAILER_FIELD = re.compile(_TOKEN + rb":[\t\x20-\x7e\x80-\xff]*")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def framing_line(stream):
    """Read one bounded framing line, including its required CRLF."""
    line = stream.readline(MAX_TRAILER_LINE + 1)
    if len(line) > MAX_TRAILER_LINE or not line.endswith(b"\r\n"):
        raise HTTPException("Incomplete or oversized chunk framing line")
    return line[:-2]


def complete_trailer(stream):
    for _ in range(MAX_TRAILER_FIELDS + 1):
        line = framing_line(stream)
        if not line:
            return
        if _TRAILER_FIELD.fullmatch(line) is None:
            raise HTTPException("Invalid chunk trailer field")
    raise HTTPException("Too many chunk trailer fields")


def exact_bytes(stream, count):
    result = bytearray()
    while len(result) < count:
        part = stream.read(count - len(result))
        if not part:
            raise HTTPException("Incomplete chunk data")
        result.extend(part)
    return bytes(result)


def complete_chunked(stream):
    """Release no decoded body until every chunk and its framing are valid."""
    if stream is None:
        raise HTTPException("Missing chunked response stream")
    body = bytearray()
    while True:
        header = _CHUNK_HEADER.fullmatch(framing_line(stream))
        if header is None:
            raise HTTPException("Invalid chunk size or extension")
        size = int(header.group(1), 16)
        if size > MAX_BYTES - len(body):
            raise HTTPException("Oversized response")
        if size == 0:
            complete_trailer(stream)
            return bytes(body)
        part = exact_bytes(stream, size)
        if exact_bytes(stream, 2) != b"\r\n":
            raise HTTPException("Invalid chunk data terminator")
        body.extend(part)


def complete_body(response):
    """Read a bounded, complete HTTP message before releasing any body bytes."""
    # urllib still handles the HTTP status, headers, connection and TLS.
    # Only chunked payload framing bypasses HTTPResponse's permissive decoder.
    framed = response.fp if isinstance(response, HTTPError) else response
    declared = response.headers.get("Content-Length")
    expected = None
    if declared is not None:
        expected = int(declared)
        if expected < 0 or expected > MAX_BYTES:
            raise ValueError("Invalid or oversized response length")
    if framed.chunked:
        body = complete_chunked(framed.fp)
    else:
        body = bytearray()
        while True:
            chunk = response.read(min(65_536, MAX_BYTES + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > MAX_BYTES:
                raise ValueError("Oversized response")
    # HTTPResponse.read(amount) deliberately tolerates early EOF for a fixed
    # Content-Length. Chunked framing is fully verified by complete_chunked.
    if expected is not None and len(body) != expected:
        raise ValueError("Incomplete HTTP message")
    return bytes(body)


def main():
    try:
        request_data = json.load(sys.stdin)
        message = request_data["message"]
        headers = {"Content-Type": "application/json", "Idempotency-Key": message["message_id"]}
        token = os.environ.get("AGENT_COMPANY_HTTP_BRIDGE_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        request = Request(request_data["url"], method="POST", headers=headers,
                          data=json.dumps(message, ensure_ascii=False).encode("utf-8"))
        failed_status = False
        try:
            response = build_opener(NoRedirect()).open(request, timeout=request_data["timeout"])
        except HTTPError as error:
            # An error status may still carry an acceptance. Read its complete
            # bounded body through the same framing checks; remain unsuccessful.
            response, failed_status = error, True
        with response:
            body = complete_body(response)
        # This private pipe is consumed by the parent, which validates and
        # retains only matching receipt metadata, never raw HTTP error content.
        sys.stdout.buffer.write(body)
        return 2 if failed_status else 0
    except (HTTPException, URLError, TimeoutError, OSError, ValueError, KeyError):
        # Do not expose request URLs, headers, payloads, or provider error bodies.
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
