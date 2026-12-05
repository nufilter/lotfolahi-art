import os, sys, tempfile, re
from pathlib import Path
_tmp = tempfile.mkdtemp()
os.environ.update(APP_ENV="development", DATA_DIR=_tmp, BACKUP_DIR=_tmp + "/bk", ART_ENV_FILE="/nonexistent",
                  SECRET_KEY="test-secret")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def app():
    from app.main import app
    return app


def csrf_of(html):
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return m.group(1) if m else ""


class Browser:
    def __init__(self, app):
        self.c = TestClient(app, raise_server_exceptions=False)
        self.csrf = ""

    def get(self, url, **kw):
        r = self.c.get(url, **kw)
        t = csrf_of(r.text)
        if t:
            self.csrf = t
        return r

    def post(self, url, data=None, **kw):
        if not self.csrf:
            self.get("/login")
        d = {"csrf_token": self.csrf}
        d.update(data or {})
        r = self.c.post(url, data=d, **kw)
        t = csrf_of(r.text)
        if t:
            self.csrf = t
        return r

    def login(self, u, p):
        self.get("/login")
        return self.post("/login", {"username": u, "password": p})


@pytest.fixture
def browser(app):
    def make():
        return Browser(app)
    return make
