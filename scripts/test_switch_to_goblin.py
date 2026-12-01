"""switch-to-goblin.sh against a temp config, with stubbed ssh and restart commands."""
import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent / "switch-to-goblin.sh"
BASE = "dashboard:\n  herdr_host: wstewarttennes@100.93.216.123\n  readback_url: https://x\n"


@pytest.fixture
def env(tmp_path):
    ssh_log, restart_log = tmp_path / "ssh.log", tmp_path / "restart.log"
    ssh = tmp_path / "ssh"
    ssh.write_text(f'#!/bin/sh\necho "$@" >> {ssh_log}\nexit "${{FAKE_SSH_RC:-0}}"\n')
    ssh.chmod(ssh.stat().st_mode | stat.S_IEXEC)
    restart = tmp_path / "restart"
    restart.write_text(f"#!/bin/sh\necho restarted >> {restart_log}\n")
    restart.chmod(restart.stat().st_mode | stat.S_IEXEC)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(BASE)
    e = dict(os.environ, SSH_BIN=str(ssh), RESTART_CMD=str(restart))
    return type("E", (), dict(cfg=cfg, env=e, ssh_log=ssh_log, restart_log=restart_log, tmp=tmp_path))


def run(e, *args, rc=0):
    env = dict(e.env, FAKE_SSH_RC=str(rc))
    return subprocess.run(["bash", str(SCRIPT), "--config", str(e.cfg), *args],
                          capture_output=True, text=True, env=env, timeout=30)


def test_adds_keys_keeps_herdr_host_and_backs_up(env):
    r = run(env)
    assert r.returncode == 0, r.stdout + r.stderr
    text = env.cfg.read_text()
    assert "  goblin_host: wstewarttennes@100.93.216.123" in text
    assert "  voice_target: auto" in text
    assert text.count("herdr_host: wstewarttennes@100.93.216.123") == 1
    assert (env.tmp / "config.yaml.bak").read_text() == BASE
    assert env.restart_log.read_text().count("restarted") == 1
    assert len(r.stdout.strip().splitlines()[-1].splitlines()) == 1


def test_second_run_changes_nothing(env):
    run(env)
    first = env.cfg.read_text()
    (env.tmp / "config.yaml.bak").write_text("sentinel")
    r = run(env)
    assert r.returncode == 0
    assert env.cfg.read_text() == first
    assert (env.tmp / "config.yaml.bak").read_text() == "sentinel"
    assert env.restart_log.read_text().count("restarted") == 1   # not restarted again


def test_dry_run_writes_nothing(env):
    r = run(env, "--dry-run")
    assert r.returncode == 0
    assert "goblin_host" in r.stdout and "voice_target" in r.stdout
    assert env.cfg.read_text() == BASE
    assert not (env.tmp / "config.yaml.bak").exists()
    assert not env.restart_log.exists()


def test_failed_check_still_writes_config_warns_and_exits_nonzero(env):
    r = run(env, rc=1)
    assert r.returncode != 0
    assert "voice_target: auto" in env.cfg.read_text()
    assert "fall back to herdr" in (r.stdout + r.stderr)


def test_smoke_check_never_sends_keys(env):
    run(env)
    run(env, rc=1)
    log = env.ssh_log.read_text()
    assert "has-session -t =goblin-pin-mayor" in log
    assert "send-keys" not in log and "send-text" not in log


def test_does_not_touch_west4_config(env):
    w = env.tmp / "config.west4.yaml"
    w.write_text(BASE)
    run(env)
    assert w.read_text() == BASE


def test_host_flag_when_no_herdr_host(env):
    env.cfg.write_text("readback_url: https://x\n")
    assert run(env).returncode != 0            # nothing to derive the host from
    r = run(env, "--host", "me@laptop")
    assert r.returncode == 0
    assert "goblin_host: me@laptop" in env.cfg.read_text()
