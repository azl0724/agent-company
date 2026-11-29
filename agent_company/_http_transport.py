"""Private, killable HTTP transport; receives operator configuration from its parent.

This file intentionally uses only the standard library so it runs with Python -I
from an installed wheel, without importing code from a bridge's working directory.
"""

import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_BYTES = 1_048_576


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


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
        with build_opener(NoRedirect()).open(request, timeout=request_data["timeout"]) as response:
            body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            return 2
        sys.stdout.buffer.write(body)
        return 0
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError):
        # Do not expose request URLs, headers, payloads, or provider error bodies.
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
