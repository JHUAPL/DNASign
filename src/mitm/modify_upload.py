from mitmproxy import http

from scramble import scramble


def request(flow: http.HTTPFlow):
    print("[MITM-INGRESS] Request hook triggered")
    if flow.request.method != "POST" or flow.request.path != "/upload":
        return

    # Check Content-Type
    content_type = flow.request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type:
        return

    # Extract boundary
    import re

    match = re.search(r"boundary=([^\s;]+)", content_type)
    if not match:
        print("[MITM-INGRESS] No boundary found")
        return

    boundary = match.group(1).strip()
    delimiter = f"--{boundary}".encode()
    end_delimiter = f"--{boundary}--".encode()

    print("[MITM-INGRESS] Intercepted and rebuilding body...")

    body = flow.request.get_content()

    # Extract user_id
    uid_match = re.search(b'name="user_id"\r\n\r\n(.+?)\r\n', body)
    filename_match = re.search(b'name="sequence_file"; filename="([^"]+)"', body)

    if not uid_match or not filename_match:
        print("[MITM-INGRESS] Could not extract form fields")
        return

    user_id = uid_match.group(1)
    filename = filename_match.group(1)

    print(f"Extracted user_id={user_id.decode()}, filename={filename.decode()}")

    file_match = re.search(
        b'name="sequence_file"; filename="[^"]+"\r\nContent-Type: application/octet-stream\r\n\r(.*?)\r\n--',
        body,
        flags=re.DOTALL,
    )

    if not file_match:
        print("[MITM-INGRESS] Could not extract file contents")
        return

    file_bytes = file_match.group(1)
    scrambled = scramble(file_bytes)

    # Rebuild body
    new_body = (
        delimiter
        + b"\r\n"
        + b'Content-Disposition: form-data; name="user_id"\r\n\r\n'
        + user_id
        + b"\r\n"
        + delimiter
        + b"\r\n"
        + b'Content-Disposition: form-data; name="sequence_file"; filename="'
        + filename
        + b'"\r\n'
        + b"Content-Type: application/octet-stream\r\n\r\n"
        + scrambled
        + b"\r\n"
        + end_delimiter
        + b"\r\n"
    )

    # 🔥 Forcefully replace the request content
    flow.request.content = new_body

    # 🔥 Ensure content-length is reset
    flow.request.headers["Content-Length"] = str(len(new_body))

    print("[MITM-INGRESS] Replaced body and set Content-Length =", len(new_body))
