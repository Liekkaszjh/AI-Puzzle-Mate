"""SQLite owns persistence; no imports from API or model modules."""
import hashlib
import json
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from math import ceil
from pathlib import Path

from .passwords import ITERATIONS, hash_password, verify_password


class Conflict(Exception):
    pass


class AuthError(Exception):
    def __init__(self, message, status=400, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version(version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS users(
 id TEXT PRIMARY KEY, display_name TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), csrf TEXT NOT NULL,
 expires_at REAL NOT NULL, current_game_id TEXT);
CREATE TABLE IF NOT EXISTS puzzles(
 id TEXT PRIMARY KEY, data TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS games(
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
 puzzle_id TEXT NOT NULL REFERENCES puzzles(id), state TEXT NOT NULL,
 version INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS messages(
 game_id TEXT NOT NULL REFERENCES games(id), position INTEGER NOT NULL,
 data TEXT NOT NULL, PRIMARY KEY(game_id, position));
CREATE TABLE IF NOT EXISTS teammate_memories(
 game_id TEXT PRIMARY KEY REFERENCES games(id), data TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS games_session ON games(session_id);
CREATE TABLE IF NOT EXISTS rate_events(bucket TEXT NOT NULL, expires_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS rate_events_bucket ON rate_events(bucket, expires_at);
CREATE INDEX IF NOT EXISTS rate_events_expiry ON rate_events(expires_at);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
CREATE TABLE IF NOT EXISTS registration_codes(
 session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
 email TEXT NOT NULL, digest TEXT NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS model_leases(
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL UNIQUE, expires_at REAL NOT NULL);
"""

DUMMY_PASSWORD_HASH = f"pbkdf2_sha256${ITERATIONS}${'0' * 32}${'0' * 64}"


def encode(value):
    return json.dumps(value, ensure_ascii=False)


class Repository:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            columns = {row[1] for row in db.execute("PRAGMA table_info(users)")}
            if "email" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN email TEXT")
            if "password_hash" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
            if "role" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'player'")
            if "is_active" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
            if "last_login_at" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN last_login_at REAL")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users(email)")
            db.execute("DELETE FROM schema_version")
            db.execute("INSERT INTO schema_version VALUES(4)")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def seed(self, puzzles):
        with self.connect() as db:
            db.executemany("INSERT OR IGNORE INTO puzzles VALUES(?,?,1)", [(p["id"], encode(p)) for p in puzzles])

    def session(self, sid=None, *, create=True):
        with self.connect() as db:
            row = db.execute("""SELECT s.* FROM sessions s JOIN users u ON u.id=s.user_id
                                WHERE s.id=? AND s.expires_at>? AND u.is_active=1""", (sid, time.time())).fetchone()
            if row:
                return dict(row), False
            if not create:
                return None, False
            sid, uid, csrf = secrets.token_urlsafe(32), str(uuid.uuid4()), secrets.token_urlsafe(24)
            db.execute("INSERT INTO users(id,display_name,created_at) VALUES(?,?,?)", (uid, "推理玩家", time.time()))
            db.execute("INSERT INTO sessions VALUES(?,?,?,?,NULL)", (sid, uid, csrf, time.time()+86400))
            return dict(db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()), True

    def cleanup(self, game_retention_days=0):
        now = time.time()
        with self.connect() as db:
            db.execute("DELETE FROM rate_events WHERE expires_at<=?", (now,))
            db.execute("DELETE FROM registration_codes WHERE expires_at<=?", (now,))
            db.execute("DELETE FROM model_leases WHERE expires_at<=?", (now,))
            if game_retention_days:
                old = """SELECT id FROM games WHERE created_at<? AND NOT EXISTS (
                         SELECT 1 FROM sessions WHERE current_game_id=games.id AND expires_at>?)"""
                cutoff = (now - game_retention_days * 86400, now)
                db.execute(f"DELETE FROM messages WHERE game_id IN ({old})", cutoff)
                db.execute(f"DELETE FROM teammate_memories WHERE game_id IN ({old})", cutoff)
                db.execute(f"UPDATE sessions SET current_game_id=NULL WHERE current_game_id IN ({old})", cutoff)
                db.execute(f"DELETE FROM games WHERE id IN ({old})", cutoff)
            db.execute("""DELETE FROM sessions WHERE expires_at<=?
                          AND NOT EXISTS (SELECT 1 FROM games WHERE session_id=sessions.id)""", (now,))
            db.execute("""DELETE FROM users WHERE email IS NULL
                          AND NOT EXISTS (SELECT 1 FROM sessions WHERE user_id=users.id)""")

    @staticmethod
    def _use_rate_limits(db, limits, now):
        for bucket, maximum, period in limits:
            row = db.execute("""SELECT COUNT(*), MIN(expires_at) FROM rate_events
                                WHERE bucket=? AND expires_at>?""", (bucket, now)).fetchone()
            if row[0] >= maximum:
                raise AuthError("请求过于频繁，请稍后重试", 429, max(1, ceil(row[1] - now)))
            db.execute("INSERT INTO rate_events VALUES(?,?)", (bucket, now + period))

    def use_rate_limits(self, *limits):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._use_rate_limits(db, limits, time.time())

    @contextmanager
    def model_slot(self, user_id):
        lease = secrets.token_urlsafe(18)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            db.execute("DELETE FROM model_leases WHERE expires_at<=?", (now,))
            count, same_user = db.execute("SELECT COUNT(*), COUNT(CASE WHEN user_id=? THEN 1 END) FROM model_leases",
                                          (user_id,)).fetchone()
            if count >= 4 or same_user:
                raise AuthError("AI 服务繁忙，请稍后重试", 429, 1)
            self._use_rate_limits(db, [(f"model:{user_id}", 10, 60)], now)
            db.execute("INSERT INTO model_leases VALUES(?,?,?)", (lease, user_id, now + 300))
        try:
            yield
        finally:
            with self.connect() as db:
                db.execute("DELETE FROM model_leases WHERE id=?", (lease,))

    def user(self, uid):
        with self.connect() as db:
            row = db.execute("SELECT id,display_name,email,role,is_active FROM users WHERE id=?", (uid,)).fetchone()
            return dict(row) if row else None

    def rename(self, uid, name):
        with self.connect() as db:
            db.execute("UPDATE users SET display_name=? WHERE id=?", (name, uid))
        return self.user(uid)

    @staticmethod
    def _rotate_session(db, old_sid, uid, source_sid=None):
        new_sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        game_id = None
        if source_sid:
            source = db.execute("SELECT current_game_id FROM sessions WHERE id=?", (source_sid,)).fetchone()
            game_id = source[0] if source else None
        db.execute("INSERT INTO sessions VALUES(?,?,?,?,?)", (new_sid, uid, csrf, time.time() + 86400, game_id))
        if game_id:
            db.execute("UPDATE games SET session_id=? WHERE id=? AND session_id=?", (new_sid, game_id, source_sid))
            db.execute("UPDATE sessions SET current_game_id=NULL WHERE id=?", (source_sid,))
        db.execute("UPDATE sessions SET expires_at=0 WHERE id=?", (old_sid,))
        return dict(db.execute("SELECT * FROM sessions WHERE id=?", (new_sid,)).fetchone())

    def issue_registration_code(self, sid, email):
        code = secrets.token_urlsafe(24)
        with self.connect() as db:
            now = time.time()
            inserted = db.execute("""INSERT OR REPLACE INTO registration_codes
                                     SELECT s.id,?,?,? FROM sessions s JOIN users u ON u.id=s.user_id
                                     WHERE s.id=? AND s.expires_at>? AND u.email IS NULL""",
                                  (email, self._code_digest(code), now + 600, sid, now))
            if not inserted.rowcount:
                raise AuthError("会话已过期，请刷新页面", 403)
        return code

    @staticmethod
    def _code_digest(code):
        return hashlib.sha256(code.encode("ascii")).hexdigest()

    def register(self, sid, email, password, display_name, code):
        email = email.strip().lower()
        digest = self._code_digest(code)
        valid_code = """SELECT 1 FROM registration_codes
                        WHERE session_id=? AND email=? AND digest=? AND expires_at>?"""
        with self.connect() as db:
            if not db.execute(valid_code, (sid, email, digest, time.time())).fetchone():
                raise AuthError("邮箱验证码无效或已过期", 400)
            if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                raise AuthError("无法创建账号，请登录或使用其他邮箱", 409)
        password_hash = hash_password(password)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            current = db.execute("""SELECT u.id,u.email FROM users u JOIN sessions s ON s.user_id=u.id
                                    WHERE s.id=? AND s.expires_at>?""", (sid, now)).fetchone()
            if not current:
                raise AuthError("会话已过期，请刷新页面", 403)
            if current["email"]:
                raise AuthError("当前已登录，请先退出", 409)
            consumed = db.execute("""DELETE FROM registration_codes
                                     WHERE session_id=? AND email=? AND digest=? AND expires_at>?""",
                                  (sid, email, digest, now))
            if not consumed.rowcount:
                raise AuthError("邮箱验证码无效或已过期", 400)
            try:
                db.execute("UPDATE users SET email=?,password_hash=?,display_name=?,last_login_at=? WHERE id=?",
                           (email, password_hash, display_name, now, current["id"]))
            except sqlite3.IntegrityError as exc:
                raise AuthError("无法创建账号，请登录或使用其他邮箱", 409) from exc
            new_session = self._rotate_session(db, sid, current["id"], sid)
        return new_session, self.user(current["id"])

    def login(self, sid, email, password):
        email = email.strip().lower()
        with self.connect() as db:
            current = db.execute("""SELECT u.email FROM users u JOIN sessions s ON s.user_id=u.id
                                    WHERE s.id=? AND s.expires_at>?""", (sid, time.time())).fetchone()
            if not current:
                raise AuthError("会话已过期，请刷新页面", 403)
            if current["email"]:
                raise AuthError("当前已登录，请先退出", 409)
            account = db.execute("SELECT id,password_hash FROM users WHERE email=?", (email,)).fetchone()
            verified = verify_password(password, account["password_hash"] if account else DUMMY_PASSWORD_HASH)
            if not account or not verified:
                raise AuthError("邮箱或密码错误", 401)
            active = db.execute("SELECT is_active FROM users WHERE id=?", (account["id"],)).fetchone()[0]
            if not active:
                raise AuthError("账号已被禁用，请联系管理员", 403)
            source = db.execute("""SELECT id FROM sessions WHERE user_id=? AND current_game_id IS NOT NULL
                                   ORDER BY expires_at DESC LIMIT 1""", (account["id"],)).fetchone()
            new_session = self._rotate_session(db, sid, account["id"], source["id"] if source else sid)
            db.execute("UPDATE users SET last_login_at=? WHERE id=?", (time.time(), account["id"]))
        return new_session, self.user(account["id"])

    def logout(self, sid):
        with self.connect() as db:
            uid = str(uuid.uuid4())
            db.execute("INSERT INTO users(id,display_name,created_at) VALUES(?,?,?)", (uid, "推理玩家", time.time()))
            new_session = self._rotate_session(db, sid, uid)
        return new_session, self.user(uid)

    def change_password(self, sid, current_password, new_password):
        with self.connect() as db:
            row = db.execute("""SELECT u.id,u.password_hash FROM users u JOIN sessions s ON s.user_id=u.id
                                WHERE s.id=? AND s.expires_at>?""", (sid, time.time())).fetchone()
            if not row or not row["password_hash"]:
                raise AuthError("请先登录", 401)
            if not verify_password(current_password, row["password_hash"]):
                raise AuthError("当前密码错误", 401)
            db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new_password), row["id"]))
            db.execute("UPDATE sessions SET expires_at=0 WHERE user_id=? AND id<>?", (row["id"], sid))
        return self.user(row["id"])

    def create_admin(self, email, password, display_name):
        email = email.strip().lower()
        with self.connect() as db:
            try:
                db.execute("""INSERT INTO users(id,display_name,created_at,email,password_hash,role)
                              VALUES(?,?,?,?,?,'admin')""",
                           (str(uuid.uuid4()), display_name, time.time(), email, hash_password(password)))
            except sqlite3.IntegrityError as exc:
                raise AuthError("该邮箱已存在", 409) from exc

    def admin_users(self, query="", limit=50, offset=0):
        pattern = f"%{query.strip()}%"
        with self.connect() as db:
            rows = db.execute("""SELECT u.id,u.email,u.display_name,u.created_at,u.last_login_at,u.is_active,
                                COUNT(g.id) AS game_count FROM users u
                                LEFT JOIN sessions s ON s.user_id=u.id
                                LEFT JOIN games g ON g.session_id=s.id
                                WHERE u.email IS NOT NULL AND u.role='player'
                                  AND (u.email LIKE ? OR u.display_name LIKE ?)
                                GROUP BY u.id ORDER BY u.created_at DESC LIMIT ? OFFSET ?""",
                              (pattern, pattern, limit, offset)).fetchall()
            total = db.execute("""SELECT COUNT(*) FROM users WHERE email IS NOT NULL AND role='player'
                                  AND (email LIKE ? OR display_name LIKE ?)""", (pattern, pattern)).fetchone()[0]
            return {"users": [dict(row) for row in rows], "total": total}

    def admin_update_user(self, uid, display_name=None, is_active=None):
        with self.connect() as db:
            row = db.execute("SELECT id FROM users WHERE id=? AND email IS NOT NULL AND role='player'", (uid,)).fetchone()
            if not row:
                raise AuthError("用户不存在", 404)
            if display_name is not None:
                db.execute("UPDATE users SET display_name=? WHERE id=?", (display_name, uid))
            if is_active is not None:
                db.execute("UPDATE users SET is_active=? WHERE id=?", (int(is_active), uid))
                if not is_active:
                    db.execute("UPDATE sessions SET expires_at=0 WHERE user_id=?", (uid,))
        return self.user(uid)

    def puzzles(self, demo=False):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT data FROM puzzles WHERE demo=1 OR ?=0", (int(demo),))]

    def load_game(self, sid):
        with self.connect() as db:
            row = db.execute("""SELECT g.* FROM games g JOIN sessions s ON s.current_game_id=g.id
                                WHERE s.id=? AND g.session_id=s.id""", (sid,)).fetchone()
            if row is None:
                return None
            state = json.loads(row["state"])
            state.update(id=row["id"], version=row["version"])
            state["puzzle"] = json.loads(db.execute("SELECT data FROM puzzles WHERE id=?", (row["puzzle_id"],)).fetchone()[0])
            state["history"] = [json.loads(item[0]) for item in db.execute("SELECT data FROM messages WHERE game_id=? ORDER BY position", (row["id"],))]
            return state

    @staticmethod
    def _state(game):
        return encode({k: v for k, v in game.items() if k not in ("puzzle", "history", "id", "version")})

    @staticmethod
    def _messages(db, game):
        db.execute("DELETE FROM messages WHERE game_id=?", (game["id"],))
        db.executemany("INSERT INTO messages VALUES(?,?,?)", [(game["id"], i, encode(m)) for i, m in enumerate(game["history"])])
        # Only publicly known question/verdict pairs enter teammate memory.
        memory = [{k: turn[k] for k in ("actor", "kind", "question", "verdict", "teammate_id", "teammate_name",
                                        "target", "rationale") if k in turn}
                  for turn in game["history"] if turn["kind"] == "question"]
        db.execute("INSERT OR REPLACE INTO teammate_memories VALUES(?,?)", (game["id"], encode(memory)))

    def start_game(self, sid, game, expected_id):
        gid = str(uuid.uuid4())
        with self.connect() as db:
            # CAS prevents a slow generation from replacing a newer game.
            result = db.execute("UPDATE sessions SET current_game_id=? WHERE id=? AND current_game_id IS ?", (gid, sid, expected_id))
            if result.rowcount != 1:
                raise Conflict("当前局已变化，请刷新后重试")
            p = game["puzzle"]
            db.execute("INSERT OR IGNORE INTO puzzles VALUES(?,?,?)", (p["id"], encode(p), int("rules" in p)))
            db.execute("INSERT INTO games VALUES(?,?,?,?,0,?)", (gid, sid, p["id"], self._state(game), time.time()))
            self._messages(db, {**game, "id": gid})
        return {**game, "id": gid, "version": 0}

    def save_game(self, sid, game):
        with self.connect() as db:
            result = db.execute("""UPDATE games SET state=?,version=version+1 WHERE id=? AND session_id=? AND version=?
                                   AND id=(SELECT current_game_id FROM sessions WHERE id=?)""",
                                (self._state(game), game["id"], sid, game["version"], sid))
            if result.rowcount != 1:
                raise Conflict("当前局已被其他请求更新，请刷新后重试")
            self._messages(db, game)
        game["version"] += 1

    def memory(self, gid):
        with self.connect() as db:
            row = db.execute("SELECT data FROM teammate_memories WHERE game_id=?", (gid,)).fetchone()
            return json.loads(row[0]) if row else []
