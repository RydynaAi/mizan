import json

import pytest

pytest.importorskip("gradio")  # the `ui` extra

from fastapi.testclient import TestClient

from mizan.config import MizanConfig
from mizan.site.build import SiteConfig, connect_sources
from mizan.ui.local import build_local_app


def test_local_server_serves_site_data_and_live_api(tmp_path):
    def never(*args):
        raise AssertionError("no analysis in this test")

    app = build_local_app(MizanConfig(), tmp_path / "out", stream=never, site_dir=tmp_path / "site")
    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200
    assert "Mizan" in page.text
    assert client.get("/data/tickers.json").json()
    assert json.loads(client.get("/data/index.json").text)["entries"] == []
    assert client.get("/data/../../etc/passwd").status_code == 404
    assert client.get("/live/config").json()["mode"] == "blocks"
    assert '"/live/"' in client.get("/config.js").text


def test_same_server_live_path_needs_no_extra_csp_host():
    assert connect_sources(SiteConfig(data=["data/"], live_space="/live/")) == []
