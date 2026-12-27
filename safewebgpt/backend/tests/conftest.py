"""The tests need PostgreSQL (DATABASE_URL, use a separate test database) and Chromium. They never call an LLM."""
import threading
import time

import pytest
import uvicorn

from app.config import settings

if not settings.database_url.endswith("_test"):
    pytest.exit("Set DATABASE_URL to a database whose name ends in _test. The tests delete its tables.", 1)
settings.llm_provider = "demo"

from app.main import app  # noqa: E402
from app.models import Base, engine  # noqa: E402
from app.pipeline.browser import chromium  # noqa: E402

SITE = "http://localhost:8000/demo"


@pytest.fixture(scope="session", autouse=True)
def server():
    Base.metadata.drop_all(engine)
    s = uvicorn.Server(uvicorn.Config(app, port=8000, log_level="warning"))
    threading.Thread(target=s.run, daemon=True).start()
    while not s.started:
        time.sleep(0.05)
    yield
    s.should_exit = True


@pytest.fixture(scope="module")
def browser():
    with chromium() as b:
        yield b
