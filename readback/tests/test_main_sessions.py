"""MAIN sessions (READBACK_MAIN list) and the server-side "only the mayor speaks" decision."""
import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def load_server(monkeypatch, tmp_path, main=None):
    monkeypatch.setenv("READBACK_DATA", str(tmp_path))
    if main is None:
        monkeypatch.delenv("READBACK_MAIN", raising=False)
    else:
        monkeypatch.setenv("READBACK_MAIN", main)
    sys.modules.pop("server", None)
    return importlib.import_module("server")


def test_default_mains(monkeypatch, tmp_path):
    s = load_server(monkeypatch, tmp_path)
    assert s.MAINS == ["truck-assistant", "mayor"]


def test_mains_parsing(monkeypatch, tmp_path):
    s = load_server(monkeypatch, tmp_path, "a, b,, ")
    assert s.MAINS == ["a", "b"]
    assert s.is_main("b") and not s.is_main("c") and not s.is_main("")


def stop_item(s, monkeypatch, name):
    monkeypatch.setattr(s, "session_name", lambda sid: name)
    monkeypatch.setattr(s, "last_turn", lambda p: ("hi", "A reply that is long enough. " * 3))
    monkeypatch.setattr(s, "summarize", lambda *a, **k: "summary")
    monkeypatch.setattr(s, "better_summary", lambda *a, **k: None)
    monkeypatch.setattr(s, "tts", lambda *a, **k: None)
    monkeypatch.setattr(s, "save", lambda: None)
    monkeypatch.setattr(s, "broadcast", lambda m: None)
    monkeypatch.setattr(s.time, "sleep", lambda t: None)
    s.items.clear()
    s.settings["others"] = False
    s.handle_hook({"hook_event_name": "Stop", "session_id": "x", "cwd": "/p/proj"})
    return s.items[-1]


@pytest.mark.parametrize("name", ["mayor", "truck-assistant"])
def test_main_stop_is_voiced(monkeypatch, tmp_path, name):
    s = load_server(monkeypatch, tmp_path)
    it = stop_item(s, monkeypatch, name)
    assert it["quiet"] is False and "say" in it


def test_other_session_stays_quiet(monkeypatch, tmp_path):
    s = load_server(monkeypatch, tmp_path)
    it = stop_item(s, monkeypatch, "builder-123")
    assert it["quiet"] is True and it["heard"] is True and "say" not in it


def test_main_session_picks_newest_main(monkeypatch, tmp_path):
    s = load_server(monkeypatch, tmp_path)
    d = tmp_path / "sessions"
    d.mkdir()
    (d / "1.json").write_text('{"sessionId":"old","name":"truck-assistant","updatedAt":1}')
    (d / "2.json").write_text('{"sessionId":"new","name":"mayor","updatedAt":5}')
    (d / "3.json").write_text('{"sessionId":"zzz","name":"other","updatedAt":9}')
    monkeypatch.setattr(s, "SESSIONS", d)
    assert s.main_session() == "new"


def test_send_to_main_goes_through_deliver(monkeypatch, tmp_path):
    s = load_server(monkeypatch, tmp_path)
    monkeypatch.setattr(s, "session_name", lambda sid: "mayor")
    seen = {}

    def fake_deliver(text, herdr_send, cfg=None, runner=None):
        seen["text"], seen["herdr"] = text, herdr_send
        return {"target": "goblin", "fallback_reason": "none", "ms": 3}
    monkeypatch.setattr(s.voice_send, "deliver", fake_deliver)
    out = s.send_to_session("sid", "hello")
    assert out["target"] == "goblin" and seen["text"] == "hello" and callable(seen["herdr"])


def test_send_to_other_session_stays_on_herdr(monkeypatch, tmp_path):
    s = load_server(monkeypatch, tmp_path)
    monkeypatch.setattr(s, "session_name", lambda sid: "builder")
    calls = []
    monkeypatch.setattr(s, "pane_for_session", lambda sid: "p1")
    monkeypatch.setattr(s, "herdr", lambda *a: calls.append(a) or "")
    monkeypatch.setattr(s.voice_send, "deliver", lambda *a, **k: pytest.fail("goblin path used"))
    out = s.send_to_session("sid", "hello")
    assert out["target"] == "herdr" and out["fallback_reason"] == "none"
    assert calls == [("pane", "send-text", "p1", "hello"), ("pane", "send-keys", "p1", "enter")]
