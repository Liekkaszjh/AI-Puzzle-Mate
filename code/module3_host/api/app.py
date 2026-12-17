import asyncio
import hmac
import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
from pathlib import Path
from time import time
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from llm import ModelClient, ModelError, load_env
from module1_puzzles.puzzles import DEMO_PUZZLES
from engine import AgentEngine
from module1_puzzles.retrieval import ApprovedPuzzleRetriever
from module3_host.storage import AuthError, Conflict, Repository
from module3_host.storage.accounts import USERNAME_PATTERN
from .security import MeteredModel, RequestBodyLimit, model_user
from .service import GameError, GameService, initial_game

logger = logging.getLogger(__name__)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
INVITE_COOKIE = "soup_beta_access"
INVITE_MAX_AGE = 7 * 86400


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BetaInvite(Payload):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class NewGame(Payload):
    source: Literal["existing", "new"] = "existing"
    play_mode: Literal["solo", "coop"] = "coop"
    teammate_count: int = Field(default=2, ge=1, le=3)
    theme: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""


class Question(Payload):
    text: Text


class FinalAnswer(Payload):
    text: Answer


DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]


class Profile(Payload):
    display_name: DisplayName


class Register(Payload):
    username: Annotated[str, StringConstraints(strip_whitespace=True, pattern=USERNAME_PATTERN)]
    password: Password
    display_name: DisplayName | None = None


class Login(Payload):
    # Migrated accounts retain their original login identifier.
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class ChangePassword(Payload):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: Password


class AdminUserUpdate(Payload):
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)] | None = None
    is_active: bool | None = None


def create_app(database_path=None, engine=None):
    load_env(Path.cwd() / ".env")
    secure_cookie = os.getenv("COOKIE_SECURE", "true").lower() != "false"
    invite_code = os.getenv("BETA_INVITE_CODE", "").strip()
    if len(invite_code) > 128:
        raise ValueError("BETA_INVITE_CODE 不能超过 128 个字符")
    invite_key = invite_code.encode()
    api_docs = os.getenv("API_DOCS", "false").lower() == "true"
    retention_days = int(os.getenv("GAME_RETENTION_DAYS", "0"))
    if retention_days < 0:
        raise ValueError("GAME_RETENTION_DAYS 必须是非负整数")

    async def cleanup_loop(repo):
        while True:
            await asyncio.sleep(600)
            try:
                await run_in_threadpool(repo.cleanup, retention_days)
            except sqlite3.OperationalError:
                logger.exception("数据库清理失败，将在下一个周期重试")

    @asynccontextmanager
    async def lifespan(app):
        repo = Repository(database_path or os.getenv("DATABASE_PATH", "data/puzzle-mate.sqlite3"))
        repo.seed(DEMO_PUZZLES)
        repo.cleanup(retention_days)
        app.state.repository = repo
        app.state.service = GameService(
            repo, engine or AgentEngine(MeteredModel(ModelClient(), repo), max_revisions=6,
                                       retriever=ApprovedPuzzleRetriever(repo.puzzles)))
        cleanup_task = asyncio.create_task(cleanup_loop(repo))
        try:
            yield
        finally:
            cleanup_task.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup_task

    app = FastAPI(title="问渊 API", version="0.2.0", lifespan=lifespan,
                  openapi_url="/openapi.json" if api_docs else None)
    app.add_middleware(RequestBodyLimit)

    @app.exception_handler(GameError)
    async def game_error(request, exc):
        return JSONResponse({"error": str(exc)}, status_code=exc.status)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"error": str(exc)}, status_code=409)

    @app.exception_handler(AuthError)
    async def auth_error(request, exc):
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        return JSONResponse({"error": str(exc)}, status_code=exc.status, headers=headers)

    @app.exception_handler(ModelError)
    async def model_error(request, exc):
        return JSONResponse({"error": str(exc)}, status_code=502)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse({"error": "请求字段、类型或长度不符合接口约定"}, status_code=422)

    def sign_invite(expires):
        signature = hmac.new(invite_key, f"puzzle-mate-beta:{expires}".encode(), sha256).hexdigest()
        return f"{expires}.{signature}"

    def has_beta_access(request):
        if not invite_key:
            return True
        token = request.cookies.get(INVITE_COOKIE, "")
        expires, _, _ = token.partition(".")
        if not (expires.isascii() and expires.isdecimal() and len(expires) <= 12):
            return False
        return int(expires) > time() and secrets.compare_digest(token.encode(), sign_invite(expires).encode())

    @app.middleware("http")
    async def security_headers(request, call_next):
        path = request.url.path
        if (path.startswith("/api/") and path not in ("/api/health", "/api/beta-access")
                and not has_beta_access(request)):
            response = JSONResponse({"error": "请输入内测邀请码后进入", "code": "invite_required"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def set_session_cookie(request, response: Response, value):
        response.set_cookie("soup_session", value["id"], httponly=True, samesite="strict", max_age=86400,
                            secure=secure_cookie or request.url.scheme == "https")

    def client_ip(request):
        return request.client.host if request.client else "unknown"

    def session(request: Request, response: Response):
        repo = request.app.state.repository
        value, _ = repo.session(request.cookies.get("soup_session"), create=False)
        read_only = request.method in ("GET", "HEAD")
        if value is None:
            if not read_only:
                raise GameError("会话已过期，请刷新页面", 403)
            if request.url.path not in ("/api/state", "/api/users/me"):
                raise AuthError("请先注册或登录", 401)
            repo.use_rate_limits((f"guest:ip:{client_ip(request)}", 30, 60), ("guest:all", 300, 60))
            value, _ = repo.session()
            set_session_cookie(request, response, value)
        if not read_only and not secrets.compare_digest(request.headers.get("X-CSRF-Token", "").encode(), value["csrf"].encode()):
            raise GameError("会话已过期，请刷新页面", 403)
        return value

    Session = Annotated[dict, Depends(session)]

    def require_user(request: Request, value, role=None):
        user = request.app.state.repository.user(value["user_id"])
        if not user or not user["username"]:
            raise AuthError("请先注册或登录", 401)
        if role and user["role"] != role:
            raise AuthError("无权执行此操作", 403)
        return user

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/beta-access")
    def beta_access(request: Request):
        return {"granted": has_beta_access(request)}

    @app.post("/api/beta-access")
    def redeem_invite(data: BetaInvite, request: Request, response: Response):
        if has_beta_access(request):
            return {"granted": True}
        request.app.state.repository.use_rate_limits((f"invite:ip:{client_ip(request)}", 10, 300))
        if not secrets.compare_digest(data.code.encode(), invite_key):
            raise AuthError("邀请码不正确，请检查后重试", 403)
        response.set_cookie(
            INVITE_COOKIE, sign_invite(int(time()) + INVITE_MAX_AGE), httponly=True,
            samesite="strict", max_age=INVITE_MAX_AGE, secure=secure_cookie or request.url.scheme == "https",
        )
        return {"granted": True}

    @app.get("/api/state")
    def state(request: Request, session: Session):
        user = request.app.state.repository.user(session["user_id"])
        if not user or not user["username"] or user["role"] != "player":
            return request.app.state.service.public(session, initial_game())
        return request.app.state.service.public(session)

    @app.get("/api/users/me")
    def me(request: Request, session: Session):
        return request.app.state.repository.user(session["user_id"])

    @app.patch("/api/users/me")
    def profile(data: Profile, request: Request, session: Session):
        require_user(request, session)
        return request.app.state.repository.rename(session["user_id"], data.display_name)

    @app.post("/api/users/register")
    def register(data: Register, request: Request, response: Response, session: Session):
        repo = request.app.state.repository
        repo.use_rate_limits((f"register:ip:{client_ip(request)}", 20, 900),
                             (f"register:session:{session['user_id']}", 10, 900))
        value, user = repo.register(
            session["id"], data.username, data.password, data.display_name or data.username.lower())
        set_session_cookie(request, response, value)
        return {"user": user, "csrf": value["csrf"]}

    @app.post("/api/users/login")
    def login(data: Login, request: Request, response: Response, session: Session):
        repo = request.app.state.repository
        username_key = sha256(data.username.lower().encode()).hexdigest()
        repo.use_rate_limits((f"login:ip:{client_ip(request)}", 30, 300),
                             (f"login:username:{username_key}", 5, 300), ("login:all", 120, 60))
        value, user = repo.login(session["id"], data.username, data.password)
        set_session_cookie(request, response, value)
        return {"user": user, "csrf": value["csrf"]}

    @app.post("/api/users/logout")
    def logout(data: Payload, request: Request, response: Response, session: Session):
        require_user(request, session)
        value, user = request.app.state.repository.logout(session["id"])
        set_session_cookie(request, response, value)
        return {"user": user, "csrf": value["csrf"]}

    @app.post("/api/users/password")
    def password(data: ChangePassword, request: Request, session: Session):
        require_user(request, session)
        return request.app.state.repository.change_password(session["id"], data.current_password, data.new_password)

    @app.get("/api/admin/users")
    def admin_users(request: Request, session: Session,
                    q: Annotated[str, Query(max_length=100)] = "",
                    limit: Annotated[int, Query(ge=1, le=100)] = 50,
                    offset: Annotated[int, Query(ge=0)] = 0):
        require_user(request, session, "admin")
        return request.app.state.repository.admin_users(q, limit, offset)

    @app.patch("/api/admin/users/{uid}")
    def admin_update(uid: str, data: AdminUserUpdate, request: Request, session: Session):
        require_user(request, session, "admin")
        if data.display_name is None and data.is_active is None:
            raise AuthError("请提供要修改的字段", 422)
        return request.app.state.repository.admin_update_user(uid, data.display_name, data.is_active)

    @app.post("/api/new")
    def start(data: NewGame, request: Request, session: Session):
        require_user(request, session, "player")
        with model_user(session):
            return request.app.state.service.start(session, data.source, data.play_mode, data.theme, data.teammate_count)

    @app.post("/api/question")
    def question(data: Question, request: Request, session: Session):
        require_user(request, session, "player")
        with model_user(session):
            return request.app.state.service.act(session, "question", data.text)

    @app.post("/api/final")
    def final(data: FinalAnswer, request: Request, session: Session):
        require_user(request, session, "player")
        with model_user(session):
            return request.app.state.service.act(session, "final", data.text)

    @app.post("/api/teammate")
    def teammate(request: Request, session: Session, data: Payload):
        require_user(request, session, "player")
        with model_user(session):
            return request.app.state.service.act(session, "teammate")

    @app.post("/api/reveal")
    def reveal(request: Request, session: Session, data: Payload):
        require_user(request, session, "player")
        return request.app.state.service.act(session, "reveal")

    return app
