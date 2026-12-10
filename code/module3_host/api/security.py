import asyncio
import os
import smtplib
import ssl
from contextlib import contextmanager
from contextvars import ContextVar
from email.message import EmailMessage

from fastapi.responses import JSONResponse

from module3_host.storage import AuthError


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


def send_registration_code(email, code):
    host = os.getenv("SMTP_HOST")
    sender = os.getenv("SMTP_FROM")
    if not host or not sender:
        raise AuthError("邮件服务尚未配置，暂时无法注册", 503)
    try:
        message = EmailMessage()
        message["From"] = sender
        message["To"] = email
        message["Subject"] = "问渊账号注册验证码"
        message.set_content(f"你的验证码是：\n\n{code}\n\n验证码 10 分钟内有效。")
        with smtplib.SMTP_SSL(host, int(os.getenv("SMTP_PORT", "465")), timeout=10,
                              context=ssl.create_default_context()) as smtp:
            if username := os.getenv("SMTP_USERNAME"):
                smtp.login(username, os.getenv("SMTP_PASSWORD", ""))
            smtp.send_message(message, to_addrs=[email])
    except (OSError, ValueError) as exc:
        raise AuthError("邮件发送失败，请稍后重试", 503) from exc
