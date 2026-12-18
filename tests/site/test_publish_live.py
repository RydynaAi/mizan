from types import SimpleNamespace

from mizan import publish


class FakeApi:
    def __init__(self, hardware):
        self.calls = []
        self.hardware = hardware

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            if name == "get_space_runtime":
                return SimpleNamespace(requested_hardware=self.hardware)
            return None

        return record


def test_publish_live_creates_public_zerogpu_space(monkeypatch, tmp_path):
    api = FakeApi(hardware="cpu-basic")
    monkeypatch.setattr(publish, "_api", lambda token: api)
    url = publish.publish_live(tmp_path, "me/mizan-live", "me/mizan-reports")
    assert url == "https://huggingface.co/spaces/me/mizan-live"
    names = [c[0] for c in api.calls]
    create = api.calls[0][2]
    assert create["space_sdk"] == "gradio"
    assert create["private"] is False
    assert create["space_hardware"] == "zero-a10g"
    assert "update_repo_settings" in names
    assert "request_space_hardware" in names
    assert (
        "add_space_variable",
        ("me/mizan-live", "MIZAN_ARCHIVE_DATASET", "me/mizan-reports"),
        {},
    ) in api.calls
    # no secret is ever written to the public Space
    assert "add_space_secret" not in names


def test_publish_live_keeps_hardware_when_already_zerogpu(monkeypatch, tmp_path):
    api = FakeApi(hardware="zero-a10g")
    monkeypatch.setattr(publish, "_api", lambda token: api)
    publish.publish_live(tmp_path, "me/mizan-live")
    names = [c[0] for c in api.calls]
    assert "request_space_hardware" not in names
    assert "add_space_variable" not in names
