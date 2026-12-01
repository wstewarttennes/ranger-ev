"""voice.js: the "sent via" line, run under node with a stub window (skipped without node)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "static" / "voice.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def sent_via(d):
    code = (
        "global.window = global; global.document = {}; global.navigator = {};"
        f"require({json.dumps(str(JS))});"
        f"console.log(JSON.stringify(window.ReadbackVoice.sentVia({json.dumps(d)})));"
    )
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_goblin():
    assert sent_via({"target": "goblin", "fallback_reason": "none"}) == "sent via goblin"


def test_fallback_shows_reason():
    assert sent_via({"target": "herdr", "fallback_reason": "no_session"}) == \
        "sent via herdr (fallback: no_session)"


def test_old_server_response_shows_nothing():
    assert sent_via({"ok": True}) == ""


def test_post_body_is_text_only():
    src = JS.read_text()
    assert 'post("/api/send", { session_id: it.session_id, text })' in src
