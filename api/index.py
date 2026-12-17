"""Vercel entry point: the whole FastAPI app runs as one serverless function."""

import json

from app.main import app as _app


async def app(scope, receive, send):
    # temporary diagnostics: which path and headers does the platform hand to the function?
    if scope["type"] == "http" and scope.get("query_string", b"") == b"__debug":
        info = {
            "path": scope.get("path"),
            "raw_path": (scope.get("raw_path") or b"").decode(),
            "root_path": scope.get("root_path"),
            "headers": sorted(k.decode() for k, _ in scope["headers"]),
            "x_vercel": {k.decode(): v.decode()[:200] for k, v in scope["headers"] if k.decode().startswith(("x-vercel", "x-matched", "x-forwarded-uri"))},
        }
        body = json.dumps(info).encode()
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": body})
        return
    await _app(scope, receive, send)
