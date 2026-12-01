"""Where a spoken message to a MAIN session goes: the goblin TUI's tmux session, or herdr.

All target logic lives here, so dropping herdr later is a config change plus deleting the
fallback branch in deliver().

  READBACK_GOBLIN_HOST     host that runs the tmux session (default: READBACK_HERDR_HOST;
                           empty or localhost = run tmux directly, readback lives on the laptop)
  READBACK_GOBLIN_SESSION  tmux session name (default goblin-pin-mayor)
  READBACK_VOICE_TARGET    goblin | herdr | auto (default auto: goblin, herdr if it fails)
"""
import logging
import os
import re
import shlex
import subprocess
import time
from dataclasses import dataclass

log = logging.getLogger("readback")

MODES = ("goblin", "herdr", "auto")
MAX_CHARS = 2000
TIMEOUT = 5
LOCAL_HOSTS = ("", "localhost", "127.0.0.1", "::1")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class DeliveryError(Exception):
    """A forced (non-fallback) send failed; str() is the short reason."""


@dataclass
class Config:
    host: str = ""
    session: str = "goblin-pin-mayor"
    mode: str = "auto"

    @classmethod
    def from_env(cls) -> "Config":
        env = os.environ
        host = env.get("READBACK_GOBLIN_HOST")
        if host is None:
            host = env.get("READBACK_HERDR_HOST", "")
        mode = (env.get("READBACK_VOICE_TARGET") or "auto").strip().lower()
        if mode not in MODES:
            log.warning("READBACK_VOICE_TARGET=%r is not one of %s; using auto", mode, MODES)
            mode = "auto"
        return cls(host.strip(), env.get("READBACK_GOBLIN_SESSION") or "goblin-pin-mayor", mode)


def clean_transcript(text: str) -> str:
    """Make dictated text safe to type: one line, no control characters, at most MAX_CHARS.
    A leading "/" stays (the mayor is a Claude session; slash commands may be wanted)."""
    text = re.sub(r"[\r\n]+", " ", text or "")
    text = _CONTROL.sub("", text).strip()
    if not text:
        raise ValueError("nothing to send")
    if len(text) > MAX_CHARS:
        log.info("voice_send: transcript truncated from %d to %d characters", len(text), MAX_CHARS)
        text = text[:MAX_CHARS].rstrip()
    return text


def goblin_command(session: str, text: str) -> str:
    """The shell line tmux runs. Text is shlex-quoted, so it is only ever an argument."""
    q = shlex.quote
    target = shlex.quote("=" + session)
    # send-keys wants a pane: a bare "=name" is "can't find pane" on tmux 3.2; "=name:" resolves.
    pane = shlex.quote("=" + session + ":")
    return (f"tmux has-session -t {target} && "
            f"tmux send-keys -t {pane} -l -- {q(text)} && "
            f"tmux send-keys -t {pane} Enter")


def goblin_send(text: str, cfg: Config, runner=subprocess.run) -> None:
    """One invocation, 5 s. Raises DeliveryError(reason) unless the whole sequence exits 0."""
    cmd = goblin_command(cfg.session, text)
    if cfg.host.lower() in LOCAL_HOSTS:
        argv = ["sh", "-c", cmd]
    else:
        argv = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", cfg.host, cmd]
    try:
        r = runner(argv, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise DeliveryError("timeout") from None
    except OSError:
        raise DeliveryError("ssh_error") from None
    if r.returncode == 0:
        return
    err = (r.stderr or "").lower()
    if argv[0] == "ssh" and r.returncode == 255:
        raise DeliveryError("ssh_error")
    if "can't find session" in err or "no server running" in err or "no sessions" in err:
        raise DeliveryError("no_session")
    raise DeliveryError(f"nonzero_exit:{r.returncode}")


def deliver(text: str, herdr_send, cfg: Config | None = None, runner=subprocess.run) -> dict:
    """Send one utterance to exactly one target. herdr_send(text) is the fallback.
    Returns {"target", "fallback_reason", "ms"}; raises ValueError (empty text) or, for a
    forced target / failed herdr fallback, the underlying error."""
    cfg = cfg or Config.from_env()
    text = clean_transcript(text)
    start, reason, target = time.monotonic(), "none", "goblin"
    if cfg.mode == "herdr":
        herdr_send(text)
        target = "herdr"
    else:
        try:
            goblin_send(text, cfg, runner)
        except DeliveryError as e:
            if cfg.mode == "goblin":
                log.info("voice_send target=goblin failed reason=%s ms=%d",
                         e, (time.monotonic() - start) * 1000)
                raise
            reason, target = str(e), "herdr"
            herdr_send(text)
    ms = int((time.monotonic() - start) * 1000)
    log.info("voice_send target=%s fallback_reason=%s ms=%d", target, reason, ms)
    return {"target": target, "fallback_reason": reason, "ms": ms}
