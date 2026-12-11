import sqlite3
import subprocess
import sys
import time
from importlib import resources

import httpx
import pytest

from parity.cli import _free_port
from parity.demo import traffic

DEMO = resources.files("parity.demo")


def _serve(tmp_path, app):
    db = tmp_path / f"{app}.db"
    with sqlite3.connect(db) as c:
        c.executescript(DEMO.joinpath("seed.sql").read_text())
    port = _free_port()
    proc = subprocess.Popen([sys.executable, str(DEMO / f"{app}.py"), str(port), str(db)])
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            httpx.get(f"{url}/products")
            return proc, url
        except httpx.ConnectError:
            time.sleep(0.1)
    proc.kill()
    pytest.fail(f"{app} did not start")


@pytest.fixture
def shops(tmp_path):
    old, old_url = _serve(tmp_path, "old_app")
    new, new_url = _serve(tmp_path, "new_app")
    yield old_url, new_url
    old.kill()
    new.kill()


def test_rewrite_has_the_three_planted_bugs(shops):
    old, new = shops
    assert httpx.get(f"{old}/products/1").json()["price"] == 49.99
    assert httpx.get(f"{new}/products/1").json()["price"] == "49.99"

    assert httpx.get(f"{old}/products/99").status_code == 404
    assert httpx.get(f"{new}/products/99").status_code == 200

    cart = {"items": [{"id": 4, "qty": 3}]}
    assert httpx.post(f"{old}/carts", json=cart).json()["total"] == 0.3
    assert httpx.post(f"{new}/carts", json=cart).json()["total"] != 0.3


def test_traffic_sends_six_requests_per_session(shops):
    old, _ = shops
    seen = []
    sent = traffic.run(old, reset=lambda: None, sessions=3,
                       on_session=lambda name, n: seen.append(name))
    assert sent == 18
    assert seen == ["shopper-0", "shopper-1", "shopper-2"]
