"""Vercel entry point: the whole FastAPI app runs as one serverless function."""

from app.main import app as _app


async def app(scope, receive, send):
    # temporary diagnostics: report the path the platform handed to the function
    if scope["type"] != "http":
        return await _app(scope, receive, send)

    async def tagged(message):
        if message["type"] == "http.response.start":
            extra = [(b"x-abd-path", (scope.get("path") or "").encode()), (b"x-abd-root", (scope.get("root_path") or "").encode()),
                     (b"x-abd-rev", b"diag2")]
            message = {**message, "headers": [*message.get("headers", []), *extra]}
        await send(message)

    await _app(scope, receive, tagged)
