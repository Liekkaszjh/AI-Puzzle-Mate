"""Characterize the selection and administrator CLI before quality refactoring."""
import importlib.util
from pathlib import Path
import sys

import pytest

from engine import AgentEngine
from llm import ModelClient
from module1_puzzles.puzzles import DEMO_PUZZLES
from module3_host.api.service import GameService
from module3_host.storage import Repository

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("create_admin_cli", ROOT / "scripts/create_admin.py")
admin_cli = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(admin_cli)


@pytest.mark.parametrize("size", [1, 2])
def test_random_selection_preserves_singleton_and_avoids_previous_puzzle(tmp_path, monkeypatch, size):
    monkeypatch.setenv("DEMO_MODE", "true")
    repo = Repository(tmp_path / "selection.sqlite3")
    repo.seed(DEMO_PUZZLES[:size])
    session, _ = repo.session()
    service = GameService(repo, AgentEngine(ModelClient()))
    previous = None
    for _ in range(4):
        result = service.start(session, "existing", "coop", "", 3)
        stored = repo.load_game(session["id"])
        assert stored["puzzle"]["id"] in {p["id"] for p in DEMO_PUZZLES[:size]}
        if previous and size > 1:
            assert stored["puzzle"]["id"] != previous
        assert "solution" not in result
        assert len(result["teammates"]) == 3
        assert result["next_actor"] == "player"
        previous = stored["puzzle"]["id"]


@pytest.mark.parametrize("username", ["ab", "a@domain.com", "a b", "汉字账号", "a" * 31])
def test_admin_rejects_invalid_username_before_password_prompt(tmp_path, monkeypatch, username):
    monkeypatch.setattr(sys, "argv", ["create_admin.py", "--username", username,
                                     "--database", str(tmp_path / "invalid.sqlite3")])
    def unexpected_prompt(_):
        pytest.fail("Invalid username must be rejected before requesting a password")
    monkeypatch.setattr(admin_cli.getpass, "getpass", unexpected_prompt)
    with pytest.raises(SystemExit) as exc:
        admin_cli.main()
    assert exc.value.code == 2
    assert not (tmp_path / "invalid.sqlite3").exists()


def test_admin_normalizes_username_and_creates_account(tmp_path, monkeypatch, capsys):
    database = tmp_path / "admin.sqlite3"
    monkeypatch.setattr(sys, "argv", ["create_admin.py", "--username", " Admin ",
                                     "--name", " 负责人 ", "--database", str(database)])
    monkeypatch.setattr(admin_cli.getpass, "getpass", lambda _: "test-only-password")
    admin_cli.main()
    with Repository(database).connect() as db:
        user = db.execute("SELECT username,display_name,role,password_hash FROM users").fetchone()
    assert tuple(user)[:3] == ("admin", "负责人", "admin")
    assert user["password_hash"] != "test-only-password"
    output = capsys.readouterr().out
    assert "admin" in output
    assert "test-only-password" not in output
