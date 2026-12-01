"""voice_send: target selection, transcript cleaning and the goblin tmux command (fake runner only)."""
import logging
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice_send as vs  # noqa: E402


class FakeRunner:
    def __init__(self, rc=0, exc=None, stderr=""):
        self.calls, self.rc, self.exc, self.stderr = [], rc, exc, stderr

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(argv, self.rc, "", self.stderr)


class Herdr:
    def __init__(self, exc=None):
        self.texts, self.exc = [], exc

    def __call__(self, text):
        if self.exc:
            raise self.exc
        self.texts.append(text)


CFG = vs.Config(host="laptop.local", session="goblin-pin-mayor", mode="auto")


def test_goblin_success_sends_once_and_never_herdr():
    r, h = FakeRunner(), Herdr()
    out = vs.deliver("hello", h, CFG, runner=r)
    assert out["target"] == "goblin" and out["fallback_reason"] == "none"
    assert len(r.calls) == 1 and h.texts == []


@pytest.mark.parametrize("runner,reason", [
    (FakeRunner(rc=255, stderr="ssh: connect to host x port 22: refused"), "ssh_error"),
    (FakeRunner(rc=1, stderr="can't find session: goblin-pin-mayor"), "no_session"),
    (FakeRunner(rc=3), "nonzero_exit:3"),
    (FakeRunner(exc=subprocess.TimeoutExpired("ssh", 5)), "timeout"),
])
def test_auto_falls_back_to_herdr_once(runner, reason):
    h = Herdr()
    out = vs.deliver("hello", h, CFG, runner=runner)
    assert out["target"] == "herdr" and out["fallback_reason"] == reason
    assert h.texts == ["hello"]


def test_forced_goblin_failure_raises_without_fallback():
    h = Herdr()
    cfg = vs.Config("h", "goblin-pin-mayor", "goblin")
    with pytest.raises(vs.DeliveryError, match="no_session"):
        vs.deliver("hi", h, cfg, runner=FakeRunner(rc=1, stderr="can't find session"))
    assert h.texts == []


def test_forced_herdr_never_touches_goblin():
    r, h = FakeRunner(), Herdr()
    out = vs.deliver("hi", h, vs.Config("h", "s", "herdr"), runner=r)
    assert out["target"] == "herdr" and out["fallback_reason"] == "none"
    assert r.calls == [] and h.texts == ["hi"]


def test_config_defaults(monkeypatch):
    for k in ("READBACK_GOBLIN_HOST", "READBACK_GOBLIN_SESSION", "READBACK_VOICE_TARGET"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("READBACK_HERDR_HOST", "truck.local")
    c = vs.Config.from_env()
    assert (c.host, c.session, c.mode) == ("truck.local", "goblin-pin-mayor", "auto")


def test_invalid_mode_becomes_auto(monkeypatch, caplog):
    monkeypatch.setenv("READBACK_VOICE_TARGET", "bogus")
    assert vs.Config.from_env().mode == "auto"


def test_log_line_parseable(caplog):
    caplog.set_level(logging.INFO)
    vs.deliver("hi", Herdr(), CFG, runner=FakeRunner())
    import re
    lines = [m for m in caplog.messages if "voice_send" in m]
    assert len(lines) == 1
    assert re.match(r"^voice_send target=(goblin|herdr) fallback_reason=\S+ ms=\d+$", lines[0])


def test_clean_strips_controls_collapses_newlines_trims():
    assert vs.clean_transcript("  hi\x1b[0m\nthere  ") == "hi[0m there"
    assert vs.clean_transcript("a\r\nb\tc\x00") == "a bc"


@pytest.mark.parametrize("bad", ["", "   ", "\x00\x01\x1b", "\n\n"])
def test_empty_rejected_without_runner_call(bad):
    r, h = FakeRunner(), Herdr()
    with pytest.raises(ValueError):
        vs.deliver(bad, h, CFG, runner=r)
    assert r.calls == [] and h.texts == []


def test_truncates_and_logs(caplog):
    caplog.set_level(logging.INFO)
    assert len(vs.clean_transcript("x" * 2500)) == 2000
    assert any("truncated" in m for m in caplog.messages)


def test_leading_slash_kept():
    assert vs.clean_transcript("/status") == "/status"


PAYLOAD = "it's \"q\" $(touch /tmp/pwn) `id` ; rm -rf /"


def test_injection_is_inert_remote():
    r = FakeRunner()
    vs.deliver(PAYLOAD, Herdr(), CFG, runner=r)
    argv, kw = r.calls[0]
    assert argv[0] == "ssh" and "laptop.local" in argv
    # the remote command is ONE argv element; the text only appears shlex-quoted
    import shlex
    remote = argv[-1]
    toks = shlex.split(remote)
    assert PAYLOAD in toks                        # survives as a single literal token
    assert "send-keys" not in PAYLOAD
    assert toks.count("send-keys") == 2


def test_command_shape_exact_target_l_and_separate_enter():
    import shlex
    r = FakeRunner()
    vs.deliver("hi", Herdr(), CFG, runner=r)
    remote = r.calls[0][0][-1]
    assert "has-session -t =goblin-pin-mayor" in remote
    assert "send-keys -t =goblin-pin-mayor: -l -- hi" in remote
    assert remote.rstrip().endswith("send-keys -t =goblin-pin-mayor: Enter")
    assert "&&" in shlex.split(remote)
    assert r.calls[0][1]["timeout"] == 5


def test_local_host_runs_tmux_directly():
    r = FakeRunner()
    vs.deliver("hi", Herdr(), vs.Config("", "goblin-pin-mayor", "auto"), runner=r)
    argv = r.calls[0][0]
    assert argv[0] != "ssh" and argv[:2] == ["sh", "-c"]


@pytest.mark.skipif(not shutil.which("tmux"), reason="needs a real tmux")
def test_real_tmux_accepts_the_send_command(tmp_path):
    """The fake runner can't tell whether tmux resolves the target; a real one can."""
    sock, name = str(tmp_path / "sock"), "goblin-pin-mayor"
    real = lambda argv, **kw: subprocess.run(  # noqa: E731
        ["sh", "-c", argv[2].replace("tmux ", f"tmux -S {sock} ")], capture_output=True, text=True, timeout=5)
    subprocess.run(["tmux", "-S", sock, "new-session", "-d", "-s", name, "cat"], check=True)
    try:
        cfg = vs.Config(host="", session=name, mode="goblin")
        out = vs.deliver("hello there", Herdr(), cfg, runner=real)
        assert out["target"] == "goblin", out
    finally:
        subprocess.run(["tmux", "-S", sock, "kill-server"], capture_output=True)
