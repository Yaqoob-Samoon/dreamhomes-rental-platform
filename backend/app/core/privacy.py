"""Keep request data out of diagnostics and personalized responses out of caches."""
import logging

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)


def redact_query(record):
    # Uvicorn passes the path with its query as a format argument, including
    # the bearer token on WebSocket acceptance and rejection.
    if isinstance(record.args, tuple):
        record.args = tuple(
            arg.partition("?")[0] if isinstance(arg, str) and arg.startswith("/") else arg
            for arg in record.args
        )
    return True


async def validation_error(request, exc):
    # Error messages, context and even unknown field names can contain input.
    errors = []
    for error in exc.errors():
        location = error["loc"]
        if error["type"] == "extra_forbidden":
            location = location[:-1]
        errors.append({"loc": location, "type": error["type"], "msg": "Invalid input"})
    return JSONResponse({"detail": errors}, status_code=422)


class PrivacyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)

        started = finished = False

        async def protected_send(message):
            nonlocal started, finished
            if message["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            elif message["type"] == "websocket.close":
                finished = True
            elif message["type"] == "http.response.body":
                finished = not message.get("more_body", False)
            await send(message)

        try:
            await self.app(scope, receive, protected_send)
        except Exception as exc:
            route = getattr(scope.get("route"), "path", "unknown")
            logger.error("%s on %s (%s)", scope["type"], route, type(exc).__name__)
            if finished:
                return
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1011})
            elif not started:
                response = JSONResponse({"detail": "Internal server error"}, status_code=500)
                await response(scope, receive, protected_send)
            else:
                # A partial response cannot safely be replaced or marked complete.
                raise RuntimeError("Response interrupted") from None
