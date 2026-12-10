"""Launch a demo API with a temporary mail outbox for browser tests."""
import hashlib
import os
from pathlib import Path

import uvicorn

from module3_host.api.app import create_app


def write_test_mail(email, code):
    filename = hashlib.sha256(email.encode()).hexdigest()
    (Path(os.environ["E2E_TEMP"]) / filename).write_text(code, encoding="ascii")


if __name__ == "__main__":
    os.environ["DEMO_MODE"] = "true"
    database = Path(os.environ["E2E_TEMP"]) / "e2e.sqlite3"
    uvicorn.run(create_app(database, registration_mailer=write_test_mail), host="127.0.0.1", port=8001)
