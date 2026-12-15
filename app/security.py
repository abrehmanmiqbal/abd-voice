"""API-key auth, rate limiting, Twilio signature validation, security headers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from .config import get_settings


def require_api_key(request: Request) -> None:
    """If API_KEY is set, protect the patient API with it (header X-API-Key)."""
    key = get_settings().api_key
    if not key:
        return
    given = request.headers.get("x-api-key", "")
    if not hmac.compare_digest(given.encode(), key.encode()):
        raise HTTPException(401, "A valid X-API-Key header is required.")


class RateLimiter:
    """Sliding window per client IP. In-memory: one worker, by design."""

    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> None:
        limit = get_settings().rate_limit_per_min
        if limit <= 0:
            return
        now = time.time()
        q = self.hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many requests. Please slow down.")
        q.append(now)
        if len(self.hits) > 5000:
            for k in [k for k, d in self.hits.items() if not d or now - d[-1] > 60]:
                self.hits.pop(k, None)


limiter = RateLimiter()


def rate_limit(request: Request) -> None:
    limiter.check(request.client.host if request.client else "unknown")


def twilio_signature(url: str, params: dict, token: str) -> str:
    """Twilio's documented scheme: HMAC-SHA1 over the URL plus sorted key+value pairs."""
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def verify_twilio(request: Request, params: dict) -> None:
    s = get_settings()
    if not s.twilio_auth_token:
        return  # signature checking is opt-in; production should set the token
    base = s.public_base_url or str(request.base_url).rstrip("/")
    url = base + request.url.path
    expected = twilio_signature(url, params, s.twilio_auth_token)
    if not hmac.compare_digest(request.headers.get("x-twilio-signature", ""), expected):
        raise HTTPException(403, "Invalid Twilio signature.")


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "microphone=(self), camera=()",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; media-src 'self' blob:; frame-ancestors 'none'"
    ),
}
