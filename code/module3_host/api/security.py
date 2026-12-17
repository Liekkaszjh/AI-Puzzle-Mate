import asyncio
from contextlib import contextmanager
from contextvars import ContextVar

from fastapi.responses import JSONResponse


MAX_BODY_BYTES = 32 * 1024
_model_user = ContextVar("model_user")


class RequestBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return

        body = bytearray()
        try:
            async with asyncio.timeout(10):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > MAX_BODY_BYTES:
                        response = JSONResponse({"error": "请求体过大"}, status_code=413)
                        await response(scope, receive, send)
                        return
                    body.extend(chunk)
                    if not message.get("more_body"):
                        break
        except TimeoutError:
            response = JSONResponse({"error": "读取请求超时"}, status_code=408)
            await response(scope, receive, send)
            return

        async def replay():
            nonlocal body
            if body is None:
                return await receive()
            data = bytes(body)
            body = None
            return {"type": "http.request", "body": data}

        await self.app(scope, replay, send)


@contextmanager
def model_user(session):
    token = _model_user.set(session["user_id"])
    try:
        yield
    finally:
        _model_user.reset(token)


class MeteredModel:
    def __init__(self, client, repository):
        self.client = client
        self.repository = repository
        self.demo = client.demo

    def complete_json(self, system, payload, max_tokens=1200):
        with self.repository.model_slot(_model_user.get()):
            return self.client.complete_json(system, payload, max_tokens=max_tokens)
