"""Host/Origin guard and optional desktop token for the local server."""
import secrets
from http.cookies import SimpleCookie
from typing import Optional
from urllib.parse import parse_qs

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
COOKIE = "nex"
# None means dev mode (no token). desktop.py sets it before serving.
TOKEN: Optional[str] = None


def _hostname(host: str) -> str:
    if host.startswith("["):  # IPv6 literal: never allowed
        return ""
    return host.split(":", 1)[0].lower()


class LocalGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        headers = {k: v for k, v in scope.get("headers", [])}
        host = headers.get(b"host", b"").decode("latin-1")
        origin = headers.get(b"origin")

        if _hostname(host) not in ALLOWED_HOSTS:
            return await self._reject(scope, send)
        if origin is not None and origin.decode("latin-1") != "http://" + host:
            return await self._reject(scope, send)

        token = TOKEN
        if token is not None:  # only None is dev mode
            if not token:  # an empty token would match an empty cookie: fail closed
                return await self._reject(scope, send)
            if scope["type"] == "http":
                query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
                given = query.get("t", [None])[0]
                if given is not None and secrets.compare_digest(given.encode(), token.encode()):
                    await send({
                        "type": "http.response.start",
                        "status": 302,
                        "headers": [
                            (b"location", b"/"),
                            (b"set-cookie",
                             f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/".encode()),
                            (b"content-length", b"0"),
                        ],
                    })
                    await send({"type": "http.response.body", "body": b""})
                    return
            jar = SimpleCookie()
            try:
                jar.load(headers.get(b"cookie", b"").decode("latin-1"))
            except Exception:
                pass
            morsel = jar.get(COOKIE)
            if morsel is None or not secrets.compare_digest(morsel.value.encode(), token.encode()):
                return await self._reject(scope, send)

        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(scope, send):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await send({
            "type": "http.response.start",
            "status": 403,
            "headers": [(b"content-type", b"text/plain; charset=utf-8"),
                        (b"content-length", b"9")],
        })
        await send({"type": "http.response.body", "body": b"forbidden"})
