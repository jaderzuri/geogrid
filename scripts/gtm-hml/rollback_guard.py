"""ASGI entry point for the previous image during a GTM rollback."""

from starlette.responses import PlainTextResponse

from app.main import app as legacy_app


async def app(scope, receive, send):
    if scope["type"] == "http":
        path = scope["path"]
        prefix = "/api/commercial/admin"
        if path == prefix or path.startswith(prefix + "/"):
            response = PlainTextResponse("Commercial administration suspended during rollback", status_code=503)
            await response(scope, receive, send)
            return
    await legacy_app(scope, receive, send)
