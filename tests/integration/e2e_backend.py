"""Launch a demo API backed by a temporary database for browser tests."""
import os
from pathlib import Path

import uvicorn

from module3_host.api.app import create_app


if __name__ == "__main__":
    os.environ["DEMO_MODE"] = "true"
    database = Path(os.environ["E2E_TEMP"]) / "e2e.sqlite3"
    uvicorn.run(create_app(database), host="127.0.0.1", port=8001)
