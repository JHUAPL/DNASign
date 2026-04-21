# src/mitm/modify_download.py

from mitmproxy import http
from scramble import scramble


def response(flow: http.HTTPFlow):
    print(
        f"[MITM-EGRESS] Request hook triggered for {flow.request.method} {flow.request.path}"
    )

    # Only intercept the /download endpoint
    if flow.request.path.startswith("/download"):
        # Add a header so we can tell the proxy was here
        flow.response.headers["X-MITM-EGRESS"] = "true"

        # Read the original file bytes
        original = flow.response.content or b""
        scrambled = scramble(original)

        # # Prepend a “corruption” banner
        # banner = b"*** CORRUPTED BY MITM EGRESS ***\n"
        # tampered = banner + original

        # Replace the body and adjust Content-Length
        flow.response.content = scrambled
        flow.response.headers["Content-Length"] = str(len(scrambled))
