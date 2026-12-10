import asyncio
import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, suppress
from email.errors import HeaderParseError
from email.headerregistry import Address
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from llm import ModelClient, ModelError, load_env
from module1_puzzles.puzzles import DEMO_PUZZLES
from engine import AgentEngine
from module1_puzzles.retrieval import ApprovedPuzzleRetriever
from module3_host.storage import AuthError, Conflict, Repository
from .security import MeteredModel, RequestBodyLimit, model_user, send_registration_code
from .service import GameError, GameService, initial_game

logger = logging.getLogger(__name__)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class NewGame(Payload):
    source: Literal["existing", "new"] = "existing"
    play_mode: Literal["solo", "coop"] = "coop"
    teammate_count: int = Field(default=2, ge=1, le=3)
    theme: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""


class Question(Payload):
    text: Text


class FinalAnswer(Payload):
    text: Answer


class Profile(Payload):
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


Email = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254,
                                          pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]


def registration_address(value):
    try:
        if value.isascii() and Address(addr_spec=value).addr_spec == value:
            return value.lower()
    except (ValueError, HeaderParseError, IndexError):
        pass
    raise ValueError("邮箱格式无效")


RegistrationEmail = Annotated[Email, AfterValidator(registration_address)]


class RegistrationCode(Payload):
    email: RegistrationEmail


class Register(Profile):
    email: RegistrationEmail
    password: Password
    verification_code: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{32}$")]


class Login(Payload):
    email: Email
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class ChangePassword(Payload):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: Password


class AdminUserUpdate(Payload):
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)] | None = None
    is_active: bool | None = None


def create_app(database_path=None, engine=None, *, registration_mailer=None):
    load_env(Path.cwd() / ".env")
    secure_cookie = os.getenv("COOKIE_SECURE", "true").lower() != "false"
    api_docs = os.getenv("API_DOCS", "false").lower() == "true"
    retention_days = int(os.getenv("GAME_RETENTION_DAYS", "0"))
    if retention_days < 0:
        raise ValueError("GAME_RETENTION_DAYS 必须是非负整数")
    mailer = registration_mailer or send_registration_code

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
            repo, engine or AgentEngine(MeteredModel(ModelClient(), repo), retriever=ApprovedPuzzleRetriever(repo.puzzles)))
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

    @app.middleware("http")
    async def security_headers(request, call_next):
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
        if not user or not user["email"]:
            raise AuthError("请先注册或登录", 401)
        if role and user["role"] != role:
            raise AuthError("无权执行此操作", 403)
        return user

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/state")
    def state(request: Request, session: Session):
        user = request.app.state.repository.user(session["user_id"])
        if not user or not user["email"] or user["role"] != "player":
            return request.app.state.service.public(session, initial_game())
        return request.app.state.service.public(session)

    @app.get("/api/users/me")
    def me(request: Request, session: Session):
        return request.app.state.repository.user(session["user_id"])

    @app.patch("/api/users/me")
    def profile(data: Profile, request: Request, session: Session):
        require_user(request, session)
        return request.app.state.repository.rename(session["user_id"], data.display_name)

    def require_guest(repo, session):
        user = repo.user(session["user_id"])
        if not user:
            raise AuthError("会话已过期，请刷新页面", 403)
        if user["email"]:
            raise AuthError("当前已登录，请先退出", 409)

    @app.post("/api/users/registration-code", status_code=202)
    def registration_code(data: RegistrationCode, request: Request, session: Session):
        repo = request.app.state.repository
        require_guest(repo, session)
        email_key = sha256(data.email.encode()).hexdigest()
        repo.use_rate_limits((f"mail:ip:{client_ip(request)}", 10, 900),
                             (f"mail:email:{email_key}", 3, 900), ("mail:all", 60, 60))
        mailer(data.email, repo.issue_registration_code(session["id"], data.email))
        return {"message": "验证码已发送，请查收邮件"}

    @app.post("/api/users/register")
    def register(data: Register, request: Request, response: Response, session: Session):
        repo = request.app.state.repository
        require_guest(repo, session)
        repo.use_rate_limits((f"register:ip:{client_ip(request)}", 20, 900),
                             (f"register:session:{session['user_id']}", 10, 900))
        value, user = repo.register(
            session["id"], data.email, data.password, data.display_name, data.verification_code)
        set_session_cookie(request, response, value)
        return {"user": user, "csrf": value["csrf"]}

    @app.post("/api/users/login")
    def login(data: Login, request: Request, response: Response, session: Session):
        repo = request.app.state.repository
        email_key = sha256(data.email.lower().encode()).hexdigest()
        repo.use_rate_limits((f"login:ip:{client_ip(request)}", 30, 300),
                             (f"login:email:{email_key}", 5, 300), ("login:all", 120, 60))
        value, user = repo.login(session["id"], data.email, data.password)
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
