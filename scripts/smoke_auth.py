"""HTTP cookie/CSRF/protected-route smoke checks; creates no user accounts."""

import json
import os
import secrets
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener


def check_auth(base: str, origin: str) -> None:
    opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def request(path, expected, body=None, csrf=None):
        headers = {"Origin": origin, "Content-Type": "application/json"}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        message = Request(
            base + "/api/v1" + path,
            headers=headers,
            data=json.dumps(body).encode() if body is not None else None,
        )
        try:
            response = opener.open(message, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            if response.code != expected:
                raise SystemExit(
                    f"FAIL authentication HTTP smoke {path}: expected {expected}, got {response.code}"
                )
            if response.headers.get("Cache-Control") != "no-store":
                raise SystemExit("FAIL authentication response caching policy")
            return json.load(response)

    request("/auth/me", 401)
    body = {
        "email": f"smoke-{secrets.token_hex(12)}@example.com",
        "password": secrets.token_urlsafe(24),
    }
    request("/auth/login", 403, body)
    csrf = request("/auth/csrf", 200)["csrf_token"]
    rejected = request("/auth/login", 401, body, csrf)
    if rejected.get("error", {}).get("code") != "invalid_credentials":
        raise SystemExit("FAIL authentication credential error contract")
    request("/items", 401)
    print(
        "PASS authentication HTTP smoke: protected routes, cookie round trip, CSRF, credential errors"
    )


if __name__ == "__main__":
    try:
        frontend = os.environ.get("FRONTEND_URL", "http://localhost:5173").rstrip("/")
        check_auth(
            os.environ.get("BACKEND_URL", "http://localhost:8000").rstrip("/"), frontend
        )
        check_auth(frontend, frontend)
    except (URLError, TimeoutError, ValueError):
        raise SystemExit(
            "Authentication HTTP smoke unavailable; check running services"
        ) from None
