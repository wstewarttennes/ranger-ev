"""Readback: hear what your Claude Code agents said.

Every Claude session on this machine posts to /hook when it finishes a turn (Stop) or
needs you (Notification) -- see hook.sh. We pull the agent's final reply out of the
session transcript, boil it down to 1-3 spoken sentences with `claude -p --model haiku`
(runs on the logged-in subscription, no API key), and keep a feed.

Clients (the phone web app in static/, the truck dashboard, an iOS Shortcut) read the feed:
  GET  /api/feed                  recent items + settings
  GET  /api/events                server-sent events: {"type": "item"|"settings", ...}
  GET  /api/next?format=text      every unheard item as one spoken paragraph, marks them heard
                                  (for an iOS Shortcut: Get Contents of URL -> Speak Text)
  POST /api/heard   {"ids": [...]}
  GET/POST /api/settings          {"mode": "off"|"read"|"talk", "muted": [project, ...]}
                                  off = quiet until asked, read = read each new answer aloud,
                                  talk = read it aloud; the mic opens only when you tap/knob to answer
  POST /api/reply   {"text"}      answer the last thing /api/next read (the iOS Shortcut's
                                  Dictate Text step) -> {"spoken": "Sent to goblin."}
  POST /api/transcribe            audio (audio/mp4 from iOS, audio/webm) -> {"text"}, via the
                                  whisper server on west-4 (ranger-dashboard/stt-server)
  POST /api/send    {"session_id", "text"}   types it into that Claude session + Enter (goblin tmux for the
                                           main session, herdr otherwise/as fallback); replies {target, fallback_reason}
  POST /api/answer  {"session_id", "choice": "yes"|"always"|"no"}   answers a permission prompt
  GET  /api/tts?text=...          that text in a natural voice (Kokoro, local), audio/wav
  POST /api/log     {...}         the phone/kiosk reporting what the voice loop did (for debugging)

stdlib only. Listens on localhost; `tailscale serve` puts it on the tailnet over HTTPS.
Run by the dev.ranger.readback LaunchAgent.
"""
import json
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
import hashlib
import importlib.util
import io
import uuid
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

import voice_send

HOST = os.environ.get("READBACK_HOST", "127.0.0.1")
PORT = int(os.environ.get("READBACK_PORT", "8095"))
DATA = Path(os.environ.get("READBACK_DATA", Path.home() / ".local/share/readback"))
CLAUDE = os.environ.get("READBACK_CLAUDE", str(Path.home() / ".local/bin/claude"))
MODEL = os.environ.get("READBACK_MODEL", "haiku")
STATIC = Path(__file__).parent / "static"
KEEP = 300                 # feed items kept on disk
SHORT = 220                # replies this short are read as-is, no summarizing
MAX_INPUT = 8000           # chars of the reply sent to the summarizer (the end is what matters)
STT = os.environ.get("READBACK_STT", "")                     # whisper server's /transcribe URL
FILTER = Path(__file__).resolve().parents[1] / "ranger-dashboard/src/agents/dictation_filter.py"
HERDR = os.environ.get("READBACK_HERDR", str(Path.home() / ".local/bin/herdr"))
KOKORO = Path(os.environ.get("READBACK_KOKORO", DATA / "kokoro"))   # kokoro-v1.0.onnx + voices-v1.0.bin
ELEVEN_MODEL = os.environ.get("READBACK_ELEVEN_MODEL", "eleven_flash_v2_5")   # fast + cheap
# Chatterbox Turbo on west-4 (free, cloned voices): voices "cb_<name>"
CHATTERBOX = os.environ.get("READBACK_CHATTERBOX", "http://100.108.41.10:8766")
VOICES = ("af_heart", "af_bella", "af_nicole", "am_michael", "am_fenrir", "am_puck")
CHOICE = re.compile(r"^\s*❯\s*1\.\s", re.M)   # a Claude Code choice prompt, cursor on option 1

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stdout)
log = logging.getLogger("readback")

SUMMARY_PROMPT = """Below is the last reply from a coding agent to the developer it works for. \
It will be read aloud to him, maybe while he's driving. Write what he should hear: 1-3 short \
sentences, plain spoken words. No markdown, code, file paths, URLs, or numbers he can't use by ear. \
Start with the gist (what got done, what it found, or what went wrong), not a label for it. If it \
asks him a question or needs his approval, end with exactly what it needs. Casual is fine. \
Output only the sentences.

What he asked:
{prompt}

The agent's reply:
{reply}"""

lock = threading.Lock()
items: list[dict] = []
MODES = ("off", "read", "talk")
# others: also voice the other sessions' replies (off: only MAIN talks, the rest report to it)
settings = {"mode": "off", "muted": [], "voice": "af_heart", "speed": 1.05, "others": False}
# the sessions voice talks with (comma list; the newest running one is "the" main session)
MAINS = [n.strip() for n in os.environ.get("READBACK_MAIN", "truck-assistant,mayor").split(",") if n.strip()]


def is_main(name: str) -> bool:
    return bool(name) and name in MAINS
TRACKER = DATA / "tracker.md"     # MAIN's running "now working on" list, shown on the Voice tab
last_read: dict | None = None   # the newest item /api/next handed out: what /api/reply answers
listeners: list[queue.Queue] = []
jobs: queue.Queue = queue.Queue()


# ---- storage --------------------------------------------------------------------------
def load():
    global items, settings
    DATA.mkdir(parents=True, exist_ok=True)
    try:
        items = json.loads((DATA / "feed.json").read_text())
    except Exception:
        items = []
    try:
        saved = json.loads((DATA / "settings.json").read_text())
        if "auto_read" in saved and "mode" not in saved:      # the first version's on/off switch
            saved["mode"] = "read" if saved["auto_read"] else "off"
        settings.update({k: saved[k] for k in ("mode", "muted", "voice", "speed", "others") if k in saved})
    except Exception:
        pass


def save():
    tmp = DATA / "feed.json.tmp"
    tmp.write_text(json.dumps(items[-KEEP:]))
    tmp.replace(DATA / "feed.json")
    (DATA / "settings.json").write_text(json.dumps(settings))


def broadcast(msg: dict):
    for q in list(listeners):
        q.put(msg)


# ---- transcripts ----------------------------------------------------------------------
def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


def last_turn(transcript_path: str) -> tuple[str, str]:
    """(what the user asked, everything the agent said since) for the latest turn."""
    try:
        lines = Path(transcript_path).read_text(errors="replace").splitlines()
    except Exception:
        return "", ""
    said: list[str] = []
    for line in reversed(lines):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get("isSidechain"):
            continue
        msg = d.get("message") or {}
        if d.get("type") == "assistant":
            t = _text_of(msg.get("content"))
            if t.strip():
                said.append(t.strip())
        elif d.get("type") == "user" and not d.get("isMeta"):
            content = msg.get("content")
            # tool results come back as user messages; a real prompt has text in it
            if isinstance(content, list) and any(
                    isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                continue
            prompt = _text_of(content).strip()
            if prompt and not prompt.startswith("<"):
                return prompt, "\n\n".join(reversed(said))
    return "", "\n\n".join(reversed(said))


def plain(text: str) -> str:
    """Markdown-ish text -> something a speech engine won't trip over."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"[*_#>|]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def haiku(body: str) -> str:
    # no MCP servers, settings, hooks or tools: a bare one-shot is ~2s, the full CLI was 12-20s
    out = subprocess.run(
        [CLAUDE, "-p", "--model", MODEL, "--no-session-persistence", "--strict-mcp-config",
         "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "", "--tools", ""],
        input=body, capture_output=True, text=True, timeout=90, cwd=DATA,
        env={**os.environ, "READBACK_SKIP": "1"},   # don't let this session feed itself
    )
    text = plain(out.stdout)
    if out.returncode != 0 or not text:
        raise RuntimeError(f"rc={out.returncode}: {out.stderr[-300:]}")
    return text


PROMPT_PROMPT = """This is the bottom of a coding agent's terminal, stopped and waiting on the \
developer. Write what he should hear, plain spoken words, no paths or flags unless they matter:
- If it's asking permission to do something: ONE short sentence on what it wants to do (the \
actual command or change), ending with "Yes or no?".
- If it's asking him a question with options: the question in one short sentence, then the \
options numbered out loud ("One, ... Two, ..."), a few words each.
Output only that.

{screen}"""

OPTION = re.compile(r"^\s*(?:❯\s*)?(\d+)\.\s+(.+?)\s*$", re.M)


def read_prompt(session_id: str) -> tuple[str, list[str]] | None:
    """(screen, option labels) of a choice prompt the session is waiting on, else None."""
    p = pane_info(session_id)
    if p is None or p.get("agent_status") != "blocked":   # waiting on you, per herdr
        return None
    # recent, not just visible: a long command pushes its description off the top
    screen = herdr("pane", "read", p["pane_id"], "--source", "recent", "--lines", "150")
    bottom = "\n".join(screen.rstrip().splitlines()[-25:])
    if not CHOICE.search(bottom):                  # a live prompt sits at the bottom, not in history
        return None
    tail = bottom[CHOICE.search(bottom).start():]      # options from the cursor's list down
    options = []
    for n, label in OPTION.findall(tail):
        if int(n) != len(options) + 1:
            break
        options.append(label.strip(" │|"))
    return screen, options


VERBS = {"bash command": "run a command", "edit file": "edit a file", "create file": "create a file",
         "write file": "write a file", "read file": "read a file", "fetch": "fetch a web page"}


def permission_line(screen: str, options: list[str]) -> str | None:
    """A permission prompt already says what it wants in plain words: the description under
    a Bash command ("Check readback log"), or the question itself ("Do you want to make this
    edit to voice.js?"). Read that straight off the screen -- no model, no wait. None = can't
    tell (a question with options, or an odd layout: haiku reads those)."""
    if not options or not options[0].startswith("Yes"):
        return None
    lines = [l.strip() for l in screen.splitlines()]
    q = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].startswith("Do you want")), None)
    if q is None:
        return None
    ask = lines[q].rstrip("?")
    if ask != "Do you want to proceed":
        return ask.replace("Do you want to", "Wants to", 1) + ". Yes or no?"
    # the dialog: from the full-width rule above it down to the question
    top = next((i for i in range(q - 1, -1, -1) if re.fullmatch(r"[─━]{10,}", lines[i])), None)
    if top is None:
        return None
    block = [l for l in lines[top + 1:q] if l]
    if not block:
        return None
    header, rest = block[0], block[1:]
    # a Bash command's description sits right above its box; the Tip above it can wrap
    box = next((i for i, l in enumerate(rest) if re.fullmatch(r"[╌]{10,}", l)), None)
    if box and not rest[box - 1].startswith("Tip:") and re.search(r"[A-Za-z]{3}", rest[box - 1]):
        verb = VERBS.get(header.lower(), header.lower())
        return f"Wants to {verb}: {rest[box - 1].rstrip('.')}. Yes or no?"
    desc = [l for l in rest
            if not re.fullmatch(r"[╌─━\-\s]+", l)        # the box around the command
            and not l.startswith(("│", "Tip:"))
            and "requires approval" not in l
            and re.search(r"[A-Za-z]{3}", l)]
    if not desc:
        return None
    verb = VERBS.get(header.lower(), header.lower())
    return f"Wants to {verb}: {desc[0].rstrip('.')}. Yes or no?"


def prompt_question(session_id: str) -> tuple[str, list[str]] | None:
    """What a waiting prompt asks (permission or a question with options), off the screen."""
    try:
        got = read_prompt(session_id)
    except Exception as e:
        log.warning("couldn't read the prompt: %s", e)
        return None
    if got is None:
        return None
    screen, options = got
    (DATA / "last_prompt.txt").write_text(screen)     # what the parsing below sees (debugging)
    quick = permission_line(screen, options)
    if quick:
        return quick, options
    lines = screen.rstrip().splitlines()
    try:
        return haiku(PROMPT_PROMPT.format(screen="\n".join(lines[-120:]))), options
    except Exception as e:
        log.warning("prompt summary failed: %s", e)
        return None


def opening(reply: str, limit: int = 400) -> str:
    """The first couple of sentences, cut at a word if they run long."""
    out = " ".join(re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", plain(reply))[:2])
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0] + "..."


def summarize(prompt: str, reply: str, quick: bool = False) -> str:
    """The gist for the card (and for "N replies waiting"). quick: no summarizer (~4 s) --
    the main session's reply is read whole, so its card just gets the opening."""
    said = re.findall(r"^\s*SAY:\s*(.+)$", reply, re.M)   # the truck assistant writes its own
    if said:
        return plain(said[-1])
    if len(plain(reply)) <= SHORT:
        return plain(reply)
    if quick:
        return opening(reply)
    body = SUMMARY_PROMPT.format(prompt=prompt[:1500] or "(unknown)", reply=reply[-MAX_INPUT:])
    try:
        return haiku(body)
    except Exception as e:
        log.warning("summarizer failed: %s", e)
    return opening(reply)                       # fallback: the first couple of sentences


# ---- hook handling --------------------------------------------------------------------
def handle_hook(h: dict):
    event = h.get("hook_event_name", "")
    if h.get("agent_id"):                       # subagents report to their parent, not to us
        return
    cwd = h.get("cwd") or ""
    project = Path(cwd).name or "agent"
    if event == "Notification":
        message = (h.get("message") or "").strip()
        kind, prompt, reply = "blocked", "", ""
        time.sleep(0.3)                         # let the prompt finish drawing
        asked = prompt_question(h.get("session_id", ""))
        if asked is None and (not message or "waiting for your input" in message.lower()):
            return                              # the idle nag after a Stop we already read
        summary, options = asked or (plain(re.sub(r"^Claude\s+", "", message)), [])
    elif event == "Stop":
        time.sleep(0.5)                         # let the transcript's last line land
        prompt, reply = last_turn(h.get("transcript_path", ""))
        if not reply:
            reply = h.get("last_assistant_message") or ""
        if not reply.strip():
            return
        kind = "done"
        name = session_name(h.get("session_id", ""))
        summary = summarize(prompt, reply, quick=is_main(name))
    else:
        return
    if event != "Stop":
        name = session_name(h.get("session_id", ""))
    # not the main session (and others are off): on the feed, already heard, never voiced
    quiet = not settings.get("others") and not is_main(name)
    item = {
        "id": uuid.uuid4().hex[:12], "ts": time.time(), "kind": kind, "quiet": quiet,
        "project": project, "cwd": cwd, "session_id": h.get("session_id", ""),
        "who": who_for(h.get("session_id", ""), project, name),
        "prompt": prompt[:2000], "summary": summary, "text": reply[-20000:], "heard": quiet,
        # the main session's whole reply is what's read (like reading the chat); others: the gist
        **({"say": speakable(reply)} if kind == "done" and is_main(name) else {}),
        "options": options if kind == "blocked" else [],
    }
    with lock:
        # a new turn supersedes the same session's older unheard ones
        for old in items:
            if old["session_id"] == item["session_id"] and not old["heard"]:
                old["heard"] = True
        items.append(item)
        del items[:-KEEP]
        save()
    log.info("%s %s: %s", kind, project, summary)
    # the audio, started before the clients hear about it: a Chatterbox voice starts its stream
    # (they join it with a head start) -- only if it'll be read on its own, since west-4 is one
    # at a time; the others make the file (local, cheap: a card's Play is instant later)
    if not quiet and project not in settings["muted"]:
        if not (settings.get("voice") or "").startswith("cb_"):
            threading.Thread(target=tts, args=(spoken(item),), daemon=True).start()
        elif settings.get("mode") != "off":
            Speech.release_held()               # an older reply nobody joined: this one now
            Speech.get(spoken(item), settings["voice"])
    broadcast({"type": "item", "item": item})
    if kind == "done" and is_main(name) and summary == opening(reply) and summary != plain(reply):
        # the card's gist, made after the voice has started (the summarizer takes ~4 s):
        # the opening alone can miss where a long reply ends up
        threading.Thread(target=better_summary, args=(item, prompt, reply), daemon=True).start()


def better_summary(item: dict, prompt: str, reply: str):
    gist = summarize(prompt, reply)
    with lock:
        item["summary"] = gist
        save()


def add_you(session_id: str, text: str):
    """What he said back (sent, answered, replied): kept in the feed for the thread view, as
    kind "you", already heard. /api/feed returns these under "you", not "items", and SSE
    sends them as type "you", so nothing that reads "items" ever reads them aloud."""
    with lock:
        last = next((it for it in reversed(items)
                     if it["session_id"] == session_id and it["kind"] != "you"), {})
        item = {"id": uuid.uuid4().hex[:12], "ts": time.time(), "kind": "you",
                "session_id": session_id, "project": last.get("project", "agent"),
                "who": last.get("who") or last.get("project", "agent"), "text": text[:4000], "heard": True}
        items.append(item)
        del items[:-KEEP]
        save()
    broadcast({"type": "you", "item": item})


EXPLAIN_PROMPT = """A coding agent said this to a developer who's driving and only hears it. He \
didn't get what it wants from him. In ONE or two short plain spoken sentences: what it did, \
and exactly what it needs him to say or decide. No paths, no jargon. Output only that.

{text}"""


def worker():
    while True:
        h = jobs.get()
        try:
            handle_hook(h)
        except Exception:
            log.exception("hook failed")


SESSIONS = Path.home() / ".claude" / "sessions"


def session_name(session_id: str) -> str:
    """Claude Code's own name for the session ("truck-assistant", "ftf-91"), "" if unknown."""
    for f in SESSIONS.glob("*.json"):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        if d.get("sessionId") == session_id:
            return d.get("name") or ""
    return ""


def main_session() -> str:
    """Session id of the main session (the newest one named in MAINS), "" if it isn't running."""
    best, at = "", -1
    for f in SESSIONS.glob("*.json"):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        if is_main(d.get("name") or "") and d.get("updatedAt", 0) > at:
            best, at = d.get("sessionId", ""), d.get("updatedAt", 0)
    return best


def voice_target(session_id: str, who: str, text: str) -> tuple[str, str]:
    """Where a spoken reply goes. Voice talks only with MAIN (unless "others" is on): a
    reply aimed at another session goes to MAIN instead, saying which one it was about."""
    if settings.get("others") or is_main(session_name(session_id)):
        return session_id, text
    main = main_session()
    if not main:
        return session_id, text
    return main, f"(re {who}) {text}"


def who_for(session_id: str, project: str, name: str | None = None) -> str:
    """Which session, said out loud: its name made speakable ("truck assistant", "ftf, 91");
    the project if it has none."""
    name = session_name(session_id) if name is None else name
    if not name:
        return project
    parts = name.split("-")
    if len(parts) > 1 and re.fullmatch(r"[0-9a-f]{2,3}", parts[-1]):   # the -91 / -b3 tag
        return " ".join(parts[:-1]) + ", " + parts[-1]
    return " ".join(parts)


def spoken(item: dict) -> str:
    """What gets said: the main session's whole reply as-is (it's the one voice you talk with),
    anyone else's gist with who it's from. voice.js has the same."""
    if item.get("say"):
        return item["say"]
    s = item["summary"].strip()
    if not s.endswith((".", "?", "!")):
        s += "."
    return f"{item.get('who') or item['project']}: {s}"


SAY_MAX = 1500


def speakable(reply: str) -> str:
    """A reply as it should sound read out: no code, links, paths, markdown or SAY: tags, cut
    at a sentence near SAY_MAX (the rest stays on the screen)."""
    t = re.sub(r"^\s*SAY:\s*", "", reply, flags=re.M)
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"https?://\S+?(?=[.,;:!?)]*(?:\s|$))", "a link", t)
    t = re.sub(r"^\s*[-*+]\s+", "", t, flags=re.M)                   # list bullets
    # paths: src/web/voice-tab.js -> "voice-tab", ~/dev/ranger/ -> nothing (not "mi/kWh", "and/or")
    path = re.compile(r"(?<![\w.])[~.]?/?(?:[\w.@-]+/)+([\w@-]*)(\.[A-Za-z]\w*)?")
    def short(m):
        whole = m.group(0)
        if whole.startswith(("~", "/", "./")) or whole.count("/") >= 2 or m.group(2):
            return m.group(1)
        return whole
    t = path.sub(short, t)
    t = plain(t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)                          # what a cut path left behind
    if len(t) <= SAY_MAX:
        return t
    cut = max(t.rfind(e, 0, SAY_MAX) for e in (". ", "? ", "! "))
    return (t[:cut + 1] if cut > SAY_MAX // 2 else t[:SAY_MAX].rsplit(" ", 1)[0] + ".") + " The rest is on the screen."


# ---- a natural voice (Kokoro, runs here) -----------------------------------------------
_kokoro = None
_kokoro_lock = threading.Lock()


def eleven_key() -> str:
    """ElevenLabs API key: env, else ~/.local/share/readback/elevenlabs.key (kept out of git)."""
    k = os.environ.get("ELEVENLABS_API_KEY", "")
    if not k:
        try:
            k = (DATA / "elevenlabs.key").read_text().strip()
        except Exception:
            pass
    return k


def eleven_voices() -> list[dict]:
    """The account's voices it can actually use, cached for an hour. The free plan only
    gets the premade ones over the API (library voices + clones answer 402)."""
    global _eleven_voices
    if _eleven_voices and time.time() - _eleven_voices[0] < 3600:
        return _eleven_voices[1]
    get = lambda path: json.loads(urlopen(Request(f"https://api.elevenlabs.io/v1/{path}",
                                                  headers={"xi-api-key": eleven_key()}), timeout=10).read())
    free = get("user/subscription").get("tier") == "free"
    vs = [{"id": v["voice_id"], "name": v["name"]} for v in get("voices")["voices"]
          if not free or v.get("category") == "premade"]
    _eleven_voices = (time.time(), vs)
    return vs


_eleven_voices = None


def _eleven(text: str, voice: str) -> bytes:
    req = Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
        data=json.dumps({"text": text, "model_id": ELEVEN_MODEL}).encode(),
        headers={"xi-api-key": eleven_key(), "Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=30) as r:
        return r.read()


def _kokoro_wav(text: str, voice: str, speed: float) -> bytes:
    global _kokoro
    with _kokoro_lock:
        if _kokoro is None:
            from kokoro_onnx import Kokoro
            _kokoro = Kokoro(str(KOKORO / "kokoro-v1.0.onnx"), str(KOKORO / "voices-v1.0.bin"))
        samples, rate = _kokoro.create(text, voice=voice, speed=speed, lang="en-us")
    import soundfile
    buf = io.BytesIO()
    soundfile.write(buf, samples, rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def _chatterbox(text: str, voice: str) -> bytes:
    """One wav of `text`, made a short piece at a time (long text makes west-4 babble), with
    the same beat between pieces as the stream."""
    frames, params = [], None
    with _west4:
        for piece in speech_pieces(text):
            with urlopen(f"{CHATTERBOX}/tts?" + urlencode({"text": piece, "voice": voice[3:]}), timeout=60) as r:
                w = wave.open(io.BytesIO(r.read()))
                params = params or w.getparams()
                if frames:
                    frames.append(bytes(w.getsampwidth() * w.getnchannels() * int(w.getframerate() * GAP)))
                frames.append(w.readframes(w.getnframes()))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams(params)
        out.writeframes(b"".join(frames))
    return buf.getvalue()


# Chatterbox babbles on long text. Measured (whisper, % of words right) on one real reply:
# 75 chars 100, 263: 85, 436: 99, 598: 59, 888: 6 -- and with 200-char pieces whole replies
# came out 93-98%. So: sentence-sized pieces.
PIECE = 250
TAIL = 40          # a long sentence's leftover bit shorter than this rides with the piece before


def sentences(text: str) -> list[str]:
    """Split after . ! ? that end a sentence (followed by a space or the end), so "2.9" and
    "v2.5" stay whole."""
    return [m.strip() for m in re.findall(r".+?(?:[.!?]+[\"')\]]*(?=\s|$)|$)", text, re.S) if m.strip()]


def pieces(text: str, size: int) -> list[str]:
    """Text in pieces of at most `size` chars, broken between sentences where it can; a
    sentence longer than that at its last comma / semicolon / dash (or else space) that fits."""
    out: list[str] = []
    for sentence in sentences(text) or [text]:
        while len(sentence) > size:
            head = sentence[:size]
            cut = max(head.rfind(", "), head.rfind("; "), head.rfind(" - "), head.rfind(" — "))
            cut = cut + 1 if cut > size // 2 else (head.rfind(" ") if " " in head else size)
            rest = sentence[cut:].strip()
            if len(rest) < TAIL:                    # don't leave a word or two on its own
                break
            out.append(sentence[:cut].strip()); sentence = rest
        if not sentence:
            continue
        if out and len(out[-1]) + 1 + len(sentence) <= size:
            out[-1] += " " + sentence
        else:
            out.append(sentence)
    return out or [text]


ABBREV = {"dr", "mr", "mrs", "ms", "st", "no", "vs", "etc", "eg", "ie", "approx", "jr", "sr", "inc", "co", "ft", "mt"}
OPENER = 20      # a first sentence this short ("Got it.") is made on its own: heard ~1.1-1.4 s in,
                 # not ~2.3 s. West-4's first bit is ~0.65 s of speech, so a longer one gains nothing
GAP = 0.15       # seconds of silence after each piece: the phone sees a pause there right away


def speech_pieces(text: str) -> list[str]:
    """pieces(), with a short opening sentence ("Got it.", "On it.") on its own:
    west-4 makes it whole in ~1.3 s, and the phone can play it while the rest starts."""
    first = re.match(r"[^.!?]+[.!?]+[\"')\]]*\s+", text)
    last = first and re.search(r"(\w+)\W*$", first.group())   # "Dr." / "e.g." / "No." aren't a sentence
    if (first and len(first.group().strip()) <= OPENER and text[first.end():].strip()
            and not (last and (len(last.group(1)) == 1 or last.group(1).lower() in ABBREV))):
        return [first.group().strip()] + pieces(text[first.end():], PIECE)
    return pieces(text, PIECE)


# west-4 makes speech at about real time when it's making one thing, half that when it's
# making two -- and then every stream runs dry and the voice stutters. So: one at a time.
_west4 = threading.Semaphore(1)


class Speech:
    """One Chatterbox stream of one text, shared: whoever asks for that text (the hook that
    starts it the moment a reply lands, the kiosk, the phone, a "repeat") gets what's been
    made so far at once, then the rest as west-4 makes it. Kept for a while after, so a
    repeat is instant. Everyone left before it finished (skipped), or nobody came for it
    within HOLD seconds: it stops, freeing west-4."""
    KEEP = 12
    HOLD = 10
    live: dict[str, "Speech"] = {}
    lock = threading.Lock()

    def __init__(self, text: str, voice: str):
        self.text, self.voice = text, voice
        self.chunks: list[bytes] = []
        self.done, self.failed = False, ""
        self.ctype, self.rate = "audio/L16;rate=24000;channels=1", "24000"
        self.readers, self.held = 0, True    # held: nobody's joined yet (the hook's head start), keep going
        self.cv = threading.Condition()
        self.made = time.time()
        threading.Thread(target=self._run, daemon=True).start()

    @staticmethod
    def key(text: str, voice: str) -> str:
        return voice + "|" + re.sub(r"\s+", "", text)    # (spacing differs between callers)

    @classmethod
    def get(cls, text: str, voice: str) -> "Speech":
        text = text[:2000]
        k = cls.key(text, voice)
        with cls.lock:
            s = cls.live.get(k)
            if s is None or s.failed or (s.done and not s.chunks):
                s = cls.live[k] = Speech(text, voice)
                done = sorted((k for k in cls.live if cls.live[k].done), key=lambda k: cls.live[k].made)
                for old in done[:max(0, len(cls.live) - cls.KEEP)]:   # never one still being made
                    cls.live.pop(old)
            return s

    @classmethod
    def release_held(cls):
        with cls.lock:
            for s in cls.live.values():
                with s.cv:
                    s.held = False

    def _stopped(self) -> bool:
        with self.cv:
            if self.held and time.time() - self.made > self.HOLD:
                self.held = False                # the head start nobody came for
            return not self.held and self.readers == 0

    def _run(self):
        try:
            with _west4:
                if self._stopped():               # skipped while it waited its turn
                    raise RuntimeError("nobody listening")
                for n, piece in enumerate(speech_pieces(self.text)):   # short pieces: long text makes west-4 babble
                    if n:                         # a beat between pieces, sent the moment one ends
                        with self.cv:
                            self.chunks.append(bytes(2 * int(float(self.rate or 24000) * GAP)))
                            self.cv.notify_all()
                    for attempt in (1, 2):         # a hiccup before any of a piece came: try it again
                        got = 0
                        try:
                            with urlopen(f"{CHATTERBOX}/stream?" + urlencode({"text": piece, "voice": self.voice[3:]}),
                                         timeout=30) as up:
                                self.ctype = up.headers.get("Content-Type", self.ctype)
                                self.rate = up.headers.get("X-Sample-Rate", self.rate)
                                while not self._stopped():
                                    chunk = up.read1(16384) if hasattr(up, "read1") else up.read(4096)
                                    if not chunk:
                                        break
                                    got += len(chunk)
                                    with self.cv:
                                        self.chunks.append(chunk)
                                        self.cv.notify_all()
                                else:
                                    raise RuntimeError("nobody listening")
                            break
                        except Exception as e:
                            if got or attempt == 2 or str(e) == "nobody listening":
                                raise
                            log.warning("tts stream piece %d: %s, trying again", n, e)
        except Exception as e:
            self.failed = str(e) or type(e).__name__
            if self.failed != "nobody listening":
                log.warning("tts stream: %s", self.failed)
        with self.cv:
            self.done = True
            self.cv.notify_all()

    def join(self):
        with self.cv:
            self.readers += 1
            self.held = False

    def leave(self):
        with self.cv:
            self.readers -= 1

    def read(self, i: int, wait: float = 30) -> bytes | None:
        """Chunk i, waiting for it to be made. None = no more (done, failed, or stuck)."""
        with self.cv:
            self.cv.wait_for(lambda: i < len(self.chunks) or self.done, timeout=wait)
            return self.chunks[i] if i < len(self.chunks) else None


def chatterbox_voices() -> list[dict]:
    try:
        with urlopen(f"{CHATTERBOX}/voices", timeout=3) as r:
            return [{"id": "cb_" + n, "name": f"{n.title()} (free, west-4)"} for n in json.loads(r.read())]
    except Exception:
        return []


def tts(text: str) -> tuple[bytes, str] | None:
    """(audio, content type) of `text`, cached on disk. The picked voice: Chatterbox on west-4
    (cb_*), ElevenLabs (with a key), or Kokoro (local, af_*/am_*). None = nothing worked
    (clients fall back to the browser's own voice)."""
    text = text[:2000]
    voice = settings.get("voice") or "af_heart"
    speed = float(settings.get("speed") or 1.05)
    engine = ("chatterbox" if voice.startswith("cb_") else "kokoro" if voice.startswith(("af_", "am_"))
              else "eleven" if eleven_key() else "kokoro")
    if engine == "kokoro" and not voice.startswith(("af_", "am_")):
        voice = "af_heart"
    key = hashlib.sha1(f"{voice}|{speed}|{ELEVEN_MODEL if engine == 'eleven' else ''}|{text}".encode()).hexdigest()
    ext, ctype = ("mp3", "audio/mpeg") if engine == "eleven" else ("wav", "audio/wav")
    path = DATA / "tts" / f"{key}.{ext}"
    if path.exists():
        return path.read_bytes(), ctype
    with _tts_lock:                 # one at a time: the second asker gets the first one's file
        if path.exists():
            return path.read_bytes(), ctype
        return _make_tts(text, voice, speed, engine, path, ctype)


_tts_lock = threading.Lock()


def _make_tts(text, voice, speed, engine, path, ctype):
    try:
        audio = (_eleven(text, voice) if engine == "eleven" else _chatterbox(text, voice) if engine == "chatterbox"
                 else _kokoro_wav(text, voice, speed))
    except Exception as e:
        log.warning("tts (%s) failed: %s", engine, e)
        if engine == "kokoro":
            return None
        try:                                   # out of credits / west-4 down: the local voice
            audio, ext, ctype = _kokoro_wav(text, "af_heart", speed), "wav", "audio/wav"
            path = path.with_suffix(".wav")
        except Exception:
            return None
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(audio)
    return audio, ctype


def prune_tts():
    """Cached audio older than a week goes."""
    cutoff = time.time() - 7 * 86400
    for f in (DATA / "tts").glob("*.*"):
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)


# ---- talking back (voice mode) --------------------------------------------------------
_filter = None


def clean(text: str) -> str:
    """The dictation filter is shared with the truck's dashboard: one copy, in its checkout next
    door. Loaded on first use, so if it's ever missing only voice fails, not the whole feed."""
    global _filter
    if _filter is None:
        spec = importlib.util.spec_from_file_location("dictation_filter", FILTER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _filter = module
    return _filter.clean(text)


def transcribe(audio: bytes, ctype: str) -> str:
    if not STT:
        raise RuntimeError("no speech-to-text server (READBACK_STT)")
    req = Request(STT, data=audio, headers={"Content-Type": ctype}, method="POST")
    with urlopen(req, timeout=30) as r:
        text = clean(json.loads(r.read()).get("text", ""))
    return "" if is_hallucination(text) else text


# whisper invents these from near-silence (worse on a Bluetooth headset's call profile)
HALLUCINATIONS = (
    "thank you", "thanks for watching", "thank you for watching", "co-chair", "you",
    "the end of the day is a very good thing", "bye", "subtitles by", "please subscribe",
)


def is_hallucination(text: str) -> bool:
    t = re.sub(r"[^a-z' -]", "", text.lower()).strip()
    while t:                                    # peel off phrases; all fake = nothing said
        h = next((h for h in sorted(HALLUCINATIONS, key=len, reverse=True) if t.startswith(h)), None)
        if not h:
            return False
        t = t[len(h):].strip(" -")
    return True


def herdr(*args: str) -> str:
    out = subprocess.run([HERDR, *args], capture_output=True, text=True, timeout=10)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or f"herdr {args[0]} failed")
    return out.stdout


def pane_info(session_id: str) -> dict | None:
    """herdr knows which Claude session runs in which pane (and whether it's blocked)."""
    panes = json.loads(herdr("pane", "list"))["result"]["panes"]
    for p in panes:
        if (p.get("agent_session") or {}).get("value") == session_id:
            return p
    return None


def pane_for_session(session_id: str) -> str | None:
    p = pane_info(session_id)
    return p["pane_id"] if p else None


def send_to_session(session_id: str, text: str) -> dict:
    """Type text into a session + Enter. A main session (the mayor) is reached through its goblin
    tmux session first, herdr as the fallback (voice_send); every other session is herdr only.
    Returns {"target", "fallback_reason", ...}."""
    def via_herdr(t: str):
        pane = pane_for_session(session_id)
        if pane is None:
            raise LookupError("that session isn't open anymore")
        herdr("pane", "send-text", pane, t)
        herdr("pane", "send-keys", pane, "enter")

    if is_main(session_name(session_id)):
        return voice_send.deliver(text, via_herdr)
    via_herdr(text)
    return {"target": "herdr", "fallback_reason": "none", "ms": 0}


# "talk mode" / "quiet mode", said instead of an answer: flips the mode, never reaches an agent.
# voice.js (ReadbackVoice.modeCommand) has the same.
MODE_WORDS = re.compile(r"(?:(?:switch|go|change|turn) (?:to |on |into )?)?(?:(talk|talking|conversation)|(quiet|silent)) mode"
                        r"|go (quiet)|(?:be )?(quiet) (?:now|please)")


def mode_command(text: str) -> str | None:
    t = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", "", text.lower())).strip()   # = voice.js clean()
    t = re.sub(r"^(ok|okay|hey|please) ", "", t)
    m = MODE_WORDS.fullmatch(t) if len(t.split()) <= 5 else None
    if not m:
        return None
    return "talk" if m.group(1) else "off"


def set_mode(mode: str):
    with lock:
        settings["mode"] = mode
        save()
    broadcast({"type": "settings", "settings": settings})


def yes_no(text: str) -> str | None:
    """A spoken answer to a permission prompt -> yes / always / no (None = neither).
    voice.js has the same lists."""
    t = re.sub(r"[^a-z' ]", "", text.lower()).strip()
    if len(t.split()) > 4:                 # "okay, but first..." is instructions, not a yes
        return None
    if re.search(r"\b(always|don't ask|dont ask)\b", t):
        return "always"
    if re.fullmatch(r"(yes|yeah|yep|yup|sure|ok|okay|go|go ahead|do it|approve|allow|yes please)( .*)?", t):
        return "yes"
    if re.fullmatch(r"(no|nope|nah|don't|dont|deny|stop|cancel)( .*)?", t):
        return "no"
    return None


def answer_prompt(session_id: str, choice: str = "", option: int = 0, text: str = "") -> str:
    """Answer the prompt on that session's screen: "yes" / "always" / "no", an option number,
    or your own words (declines the prompt and types them in, which is how you tell Claude
    what to do instead). Checks it's really there first, so a late answer never types into
    anything else."""
    got = read_prompt(session_id)
    if got is None:
        raise LookupError("it isn't asking anymore")
    screen, options = got
    pane = pane_for_session(session_id)
    if text:
        herdr("pane", "send-keys", pane, "esc")
        time.sleep(0.4)
        herdr("pane", "send-text", pane, text)
        herdr("pane", "send-keys", pane, "enter")
        return "your words"
    if choice == "yes":
        option = 1
    elif choice == "always":
        # "Yes, and don't ask again for ..." / "Yes, and allow access to ..." -- never the one
        # that switches the session's permission mode
        option = next((i + 1 for i, o in enumerate(options)
                       if o.startswith("Yes, and") and "mode" not in o.lower()), 0)
        if not option:
            raise LookupError("there's no always option on this one")
    elif choice == "no":
        herdr("pane", "send-keys", pane, "esc")
        return "no"
    if not 1 <= option <= len(options):
        raise LookupError(f"there's no option {option}")
    herdr("pane", "send-keys", pane, *(["down"] * (option - 1)), "enter")   # cursor starts on 1
    return options[option - 1]


def version() -> str:
    """Changes whenever a file in static/ does (the home-screen app holds on to old code)."""
    h = hashlib.sha1()
    for f in sorted(STATIC.iterdir()):
        h.update(f"{f.name}{f.stat().st_mtime_ns}".encode())
    return h.hexdigest()[:10]


# ---- http -----------------------------------------------------------------------------
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css",
         ".json": "application/json", ".webmanifest": "application/manifest+json",
         ".png": "image/png", ".svg": "image/svg+xml"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def tts_stream(self, text: str):
        """West-4's speech as it's made: raw 16-bit PCM (see Speech). What's already made
        (the hook started it when the reply landed) comes at once, the rest as it arrives."""
        voice = settings.get("voice") or ""
        if not voice.startswith("cb_") or not text.strip():
            return self.send(409, {"error": "not a streaming voice"})
        s = Speech.get(text, voice)
        s.join()
        try:
            first = s.read(0, wait=60)                 # waits its turn on west-4, then ~1s
            if first is None:
                return self.send(503, {"error": "voice server down"})
            self.send_response(200)
            self.send_header("Content-Type", s.ctype)
            self.send_header("X-Sample-Rate", s.rate)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "X-Sample-Rate")
            self.end_headers()
            i, chunk = 0, first
            try:
                while chunk is not None:
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    i += 1
                    chunk = s.read(i)
            except (BrokenPipeError, ConnectionResetError):
                pass                          # stopped listening (skipped): Speech stops if nobody's left
        finally:
            s.leave()
        self.close_connection = True

    def send(self, code: int, body, ctype="application/json"):
        if not isinstance(body, (bytes, str)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        if not url.path.startswith(("/api/events", "/api/tts")):
            log.info("GET %s (%s)", self.path[:80], (self.headers.get("User-Agent") or "")[:60])
        qs = parse_qs(url.query)
        if url.path == "/api/feed":
            with lock:
                agents = [i for i in items if i["kind"] != "you"]
                you = [i for i in items if i["kind"] == "you"]
                return self.send(200, {"items": agents[-100:][::-1], "you": you[-100:][::-1],
                                       "settings": settings})
        if url.path == "/api/settings":
            return self.send(200, settings)
        if url.path == "/api/tracker":       # MAIN's "now working on" list (markdown)
            try:
                return self.send(200, {"text": TRACKER.read_text()[:20000], "ts": TRACKER.stat().st_mtime})
            except FileNotFoundError:
                return self.send(200, {"text": "", "ts": 0})
        if url.path == "/api/next":
            return self.next_unheard(qs)
        if url.path == "/api/tts":
            out = tts(qs.get("text", [""])[0])
            if out is None:
                return self.send(503, {"error": "no voice"})
            return self.send(200, out[0], out[1])
        if url.path == "/api/tts_stream":    # Chatterbox voices: audio as it's made (409 = use /api/tts)
            return self.tts_stream(qs.get("text", [""])[0])
        if url.path == "/api/prompt":       # is that session still waiting on its prompt?
            try:
                open_ = read_prompt(qs.get("session_id", [""])[0]) is not None
            except Exception:
                open_ = True                   # can't tell: don't drop it
            return self.send(200, {"open": open_})
        if url.path == "/api/voices":
            voices = chatterbox_voices() + [{"id": v, "name": v.split("_")[1].title() + " (local)"} for v in VOICES]
            if eleven_key():
                try:
                    voices = voices[:-len(VOICES)] + [{"id": v["id"], "name": v["name"] + " (ElevenLabs)"}
                                                       for v in eleven_voices()] + voices[-len(VOICES):]
                except Exception as e:
                    log.warning("elevenlabs voices: %s", e)
            return self.send(200, {"voices": voices})
        if url.path == "/api/events":
            return self.events()
        if url.path == "/api/version":
            return self.send(200, {"version": version()})
        name = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
        f = (STATIC / name).resolve()
        if f.is_file() and STATIC.resolve() in f.parents:
            body = f.read_bytes()
            if f.suffix == ".html":       # the page knows its version; it reloads when that changes
                body = body.replace(b"__VERSION__", version().encode())
            return self.send(200, body, TYPES.get(f.suffix, "application/octet-stream"))
        self.send(404, {"error": "not found"})

    def do_POST(self):
        url = urlparse(self.path)
        if url.path != "/hook":
            log.info("POST %s (%s)", url.path, (self.headers.get("User-Agent") or "")[:60])
        if url.path == "/hook":
            jobs.put(self.body())
            return self.send(200, {"ok": True})
        if url.path == "/api/transcribe":
            audio = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                text = transcribe(audio, self.headers.get("Content-Type", "audio/webm"))
            except Exception as e:
                log.warning("transcribe failed: %s", e)
                return self.send(502, {"error": str(e)})
            return self.send(200, {"text": text})
        if url.path == "/api/reply":
            text = (self.body().get("text") or "").strip()
            it = last_read
            if not text:
                return self.send(200, {"spoken": "Didn't catch anything, nothing sent."})
            if mode := mode_command(text):
                set_mode(mode)
                return self.send(200, {"spoken": "Talk mode." if mode == "talk" else "Quiet mode."})
            if it is None:
                return self.send(200, {"spoken": "Nothing to answer yet."})
            if it["kind"] == "blocked":
                choice = yes_no(text)
                try:
                    answer_prompt(it["session_id"], choice or "", text="" if choice else text)
                except Exception as e:
                    return self.send(200, {"spoken": f"Couldn't answer {it['project']}: {e}."})
                add_you(it["session_id"], choice or text)
                return self.send(200, {"spoken": f"Told {it['project']} {choice or 'that'}."})
            target, text = voice_target(it["session_id"], it.get("who") or it["project"], text)
            try:
                sent = send_to_session(target, text)
            except ValueError:
                return self.send(200, {"spoken": "Didn't catch anything, nothing sent."})
            except Exception as e:
                return self.send(200, {"spoken": f"Couldn't send that to {it['project']}: {e}."})
            add_you(target, text)
            log.info("reply to %s: %s", it["project"], text)
            return self.send(200, {"spoken": f"Sent to {it['project']}.", "target": sent["target"],
                                   "fallback_reason": sent["fallback_reason"]})
        if url.path == "/api/log":
            log.info("client: %s", json.dumps(self.body())[:500])
            return self.send(200, {"ok": True})
        if url.path == "/api/answer":
            b = self.body()
            try:
                done = answer_prompt(b.get("session_id", ""), b.get("choice", ""),
                                     int(b.get("option") or 0), (b.get("text") or "").strip())
            except LookupError as e:
                return self.send(409, {"error": str(e)})
            except Exception as e:
                log.warning("answer failed: %s", e)
                return self.send(502, {"error": str(e)})
            log.info("answered %s: %s", b.get("session_id", "")[:8], done)
            add_you(b.get("session_id", ""), (b.get("text") or "").strip() or b.get("choice") or done)
            return self.send(200, {"ok": True})
        if url.path == "/api/send":
            b = self.body()
            text = (b.get("text") or "").strip()
            if not text or not b.get("session_id"):
                return self.send(400, {"error": "session_id and text needed"})
            if mode := mode_command(text):
                set_mode(mode)
                return self.send(200, {"ok": True, "mode": mode})
            with lock:
                who = next((i.get("who") or i["project"] for i in reversed(items)
                            if i["session_id"] == b["session_id"] and i["kind"] != "you"), "agent")
            target, text = voice_target(b["session_id"], who, text)
            b["session_id"] = target
            try:
                sent = send_to_session(target, text)
            except ValueError:
                return self.send(400, {"error": "nothing to send"})
            except LookupError as e:
                return self.send(404, {"error": str(e)})
            except Exception as e:
                log.warning("send failed: %s", e)
                return self.send(502, {"error": str(e)})
            log.info("sent to %s: %s", b["session_id"][:8], text)
            add_you(b["session_id"], text)
            return self.send(200, {"ok": True, "to": who_for(target, "agent"), "session_id": target,
                                   "target": sent["target"], "fallback_reason": sent["fallback_reason"]})
        if url.path == "/api/explain":       # {id}: that item again, plainer ("what do you need?")
            it_id = self.body().get("id", "")
            with lock:
                it = next((i for i in items if i["id"] == it_id), None)
            if it is None:
                return self.send(404, {"error": "no such item"})
            try:
                text = haiku(EXPLAIN_PROMPT.format(text=(it.get("text") or it.get("summary") or "")[-6000:]))
            except Exception as e:
                log.warning("explain failed: %s", e)
                return self.send(502, {"error": str(e)})
            return self.send(200, {"text": text})
        if url.path == "/api/heard":
            ids = set(self.body().get("ids") or [])
            with lock:
                for it in items:
                    if it["id"] in ids:
                        it["heard"] = True
                save()
            broadcast({"type": "heard", "ids": list(ids)})
            return self.send(200, {"ok": True})
        if url.path == "/api/settings":
            b = self.body()
            with lock:
                if b.get("mode") in MODES:
                    settings["mode"] = b["mode"]
                if isinstance(b.get("muted"), list):
                    settings["muted"] = [str(m) for m in b["muted"]]
                if isinstance(b.get("voice"), str) and re.fullmatch(r"[A-Za-z0-9_]{2,40}", b["voice"]):
                    settings["voice"] = b["voice"]     # a local voice or an ElevenLabs voice id
                if isinstance(b.get("others"), bool):
                    settings["others"] = b["others"]
                if isinstance(b.get("speed"), (int, float)) and 0.7 <= b["speed"] <= 1.5:
                    settings["speed"] = float(b["speed"])
                save()
            broadcast({"type": "settings", "settings": settings})
            return self.send(200, settings)
        self.send(404, {"error": "not found"})

    def next_unheard(self, qs):
        global last_read
        with lock:
            new = [it for it in items if not it["heard"] and it["project"] not in settings["muted"]]
            if qs.get("mark", ["1"])[0] != "0":
                for it in new:
                    it["heard"] = True
                if new:
                    save()
        if new:
            last_read = new[-1]
            broadcast({"type": "heard", "ids": [it["id"] for it in new]})
        if qs.get("format", ["json"])[0] == "text":
            # one: all of it; several: each one's gist (whole replies back to back run long)
            text = (spoken(new[0]) if len(new) == 1 else " ".join(spoken({**it, "say": ""}) for it in new)) \
                if new else "Nothing new from the agents."
            return self.send(200, text, "text/plain; charset=utf-8")
        return self.send(200, {"items": new})

    def events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        q: queue.Queue = queue.Queue()
        listeners.append(q)
        try:
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=20)
                    self.wfile.write(f"data: {json.dumps(msg)}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")   # keeps proxies + Safari from dropping it
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            listeners.remove(q)


def watch_tracker():
    """Tell the clients when the tracker file changes (it's rewritten after every change)."""
    seen = None
    while True:
        try:
            ts = TRACKER.stat().st_mtime
        except FileNotFoundError:
            ts = 0
        if seen is not None and ts != seen:
            try:
                text = TRACKER.read_text()[:20000]
            except FileNotFoundError:
                text = ""
            broadcast({"type": "tracker", "text": text, "ts": ts})
        seen = ts
        time.sleep(2)


def quiet_old_items():
    """Items from before voice went main-only have no "quiet": settle them now, or a
    reload reads the old backlog of every session (and he answers the wrong one)."""
    names: dict[str, str] = {}
    with lock:
        for it in items:
            if it["kind"] == "you" or "quiet" in it:
                continue
            sid = it["session_id"]
            if sid not in names:
                names[sid] = session_name(sid)
            it["quiet"] = not is_main(names[sid])
            if it["quiet"]:
                it["heard"] = True
        save()


def main():
    load()
    quiet_old_items()
    prune_tts()
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=watch_tracker, daemon=True).start()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    log.info("readback on http://%s:%d (data %s)", HOST, PORT, DATA)
    srv.serve_forever()


if __name__ == "__main__":
    main()
