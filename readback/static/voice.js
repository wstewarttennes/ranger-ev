/* Readback conversation loop, shared by the phone app (index.html) and the truck kiosk
 * (ranger-dashboard knob.js loads it from the readback server).
 *
 * It goes through what's new one at a time: reads it (Kokoro voice from the server, the
 * browser's own voice if that's down). It never listens on its own: a tap (or the knob) opens
 * the mic, with a beep, to answer the last one. What you say goes to
 * that agent (Claude session, via herdr on the laptop). A permission prompt takes yes / no /
 * always. Say "skip" / "repeat" / "more" / "stop" instead of an answer. Tap the screen when
 * you're done talking to send right away. (Talk and Read now both just read; Talk only
 * decides what gets read.)
 *
 *   const v = ReadbackVoice(base, { state(title, detail, cls), done(), heard(item) })
 *   v.unlock()                 call from a tap: iOS only plays audio a tap allowed once
 *   v.start(items, { once, greet })   once: end when the queue is empty instead of waiting
 *   v.reply(item)              take an answer to this one (no reading first)
 *   v.incoming(item)           a new answer landed: read it (now, or after the current one)
 *   v.speak(text)              just say something (Promise)
 *   v.press(words)             a button: same as saying it ("yes", "skip", "2"...), cuts reading short
 *   v.tap(); v.stop(); v.on
 *   v.expectAnswer(sid)        you just asked that session something (null: the main one)
 *   v.wantsAnswer(item)        is this the answer to it? (once: true, then it's used up) --
 *                              in Quiet, that answer is the one thing that gets read
 *   ReadbackVoice.modeCommand(text)   "talk mode" / "quiet mode" -> "talk" / "off" / null
 *
 * While it talks, a tap cuts it off, and so does saying "stop" / "quiet" -- that only while a
 * mic he opened (a tap to answer) is still live; see bargeIn.
 */
(function () {
  const clean = text => text.toLowerCase().replace(/[^a-z0-9' ]/g, "").replace(/\s+/g, " ").trim();

  // Short things you say to the loop itself, not to the agent ("can you repeat that",
  // "skip this one"). Anything longer than a few words goes to the agent.
  const COMMANDS = [
    ["explain", /\b(what do you need|what does it (want|need)|what is it asking|whats it asking|what do you mean|i dont get (it|that)|i didnt get (it|that)|dont understand|didnt understand)\b|^(what|sorry what|wait what)$/],
    ["repeat", /\b(repeat|again|come again|what was that|didn't catch|didnt catch|huh|pardon)\b/],
    ["skip", /\b(skip|next|move on|later|pass)\b/],
    ["more", /\b(more|full (thing|reply|answer)|details|read (it )?all|whole thing)\b/],
    ["stop", /\b(stop|exit|quit|goodbye|bye|that's all|thats all|end voice|voice off)\b/],
  ];
  function command(text) {
    const t = clean(text);
    if (t.split(" ").length > 5) return null;
    for (const [k, re] of COMMANDS) if (re.test(t)) return k;
    return null;
  }

  // "talk mode" / "quiet mode" said instead of an answer (server.py mode_command has the same)
  const MODE_WORDS = /^(?:(?:switch|go|change|turn) (?:to |on |into )?)?(?:(talk|talking|conversation)|(quiet|silent)) mode$|^go (quiet)$|^(?:be )?(quiet) (?:now|please)$/;
  // "sent via goblin", or "sent via herdr (fallback: no_session)" when goblin couldn't be reached
  function sentVia(d) {
    if (!d || !d.target) return "";
    const why = d.fallback_reason && d.fallback_reason !== "none" ? ` (fallback: ${d.fallback_reason})` : "";
    return `sent via ${d.target}${why}`;
  }

  function modeCommand(text) {
    const t = clean(text).replace(/^(ok|okay|hey|please) /, "");
    const m = t.split(" ").length <= 5 && t.match(MODE_WORDS);
    return !m ? null : m[1] ? "talk" : "off";
  }
  // said over the voice to cut it off (barge-in): only these, said on their own
  const CUT = /^(stop|stop it|stop talking|ok stop|okay stop|quiet|be quiet|shh+|shush|hush|enough|hold on|wait|pause|shut up)$/;

  // what something said over the voice means: cut it off (and maybe flip the mode), or nothing.
  // A stop word in the voice's own words near where it's reading (`where`, in chars) is the
  // mic hearing the speaker, not him.
  function bargeVerdict(said, text, where) {
    const t = clean(said), mode = modeCommand(said);
    if (mode) return { cut: true, mode, own: false };
    if (!t || !CUT.test(t)) return { cut: false, own: false };
    const near = clean(text.slice(Math.max(0, where - 300), where + 250));   // ~15 s back, ~14 s ahead
    const own = new RegExp(`\\b${t}\\b`).test(near);
    return { cut: !own, own };
  }

  // "thanks" / "cool" / "got it": done with this one, nothing to send (it'd burn an agent turn)
  const thanks = text => {
    const t = clean(text);
    return t.split(" ").length <= 3 &&
      /^(thanks|thank you|thank u|thx|ty|cool|ok|okay|k|got it|sounds good|sounds great|sounds perfect|love it|nice|great|perfect|awesome|sweet|word|bet|alright|all right|all good|good)( .*)?$/.test(t);
  };

  // a spoken answer to a permission prompt (server.py yes_no has the same lists)
  // Only a short answer counts: "okay, but first change the header" is instructions, not a yes.
  function yesNo(text) {
    const t = clean(text);
    if (t.split(" ").length > 4) return null;
    if (/\b(always|don't ask|dont ask)\b/.test(t)) return "always";
    if (/^(yes|yeah|yep|yup|sure|ok|okay|go|go ahead|do it|approve|allow|yes please)( .*)?$/.test(t)) return "yes";
    if (/^(no|nope|nah|don't|dont|deny|cancel)( .*)?$/.test(t)) return "no";
    return null;
  }

  // "two", "option 2", "the second one", or the option's own words -> its number
  const NUMS = { one: 1, first: 1, two: 2, second: 2, to: 2, too: 2, three: 3, third: 3, four: 4, fourth: 4,
                 for: 4, five: 5, fifth: 5, six: 6, sixth: 6 };
  function pickOption(text, options) {
    const t = clean(text).replace(/^(go with |pick |choose |let's do |lets do )?(the |option |number )*/, "")
                         .replace(/\b(first|second|third|fourth|fifth|sixth) one$/, "$1").replace(/ please$/, "");
    const words = t.split(" ");
    if (words.length <= 3) {
      for (const w of words) {
        const n = /^\d+$/.test(w) ? +w : NUMS[w];
        if (n && n <= options.length) return n;
      }
    }
    const i = options.findIndex(o => clean(o) === t || (t.length > 3 && clean(o).startsWith(t)));
    return i >= 0 ? i + 1 : 0;
  }

  // which session, out loud and on screen ("truck assistant", "ftf, 91"; the server works it out)
  const who = it => it.who || it.project || "agent";

  function spoken(it) {
    if (it.say) return it.say;                                  // the main session: its whole reply
    let s = (it.summary || "").trim();
    if (!/[.?!]$/.test(s)) s += ".";
    return `${who(it)}: ${s}`;                                  // always says who's talking
  }

  function plainText(t) {
    return (t || "").replace(/```[\s\S]*?```/g, " ").replace(/`([^`]*)`/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replace(/https?:\/\/\S+/g, "a link")
      .replace(/[*_#>|]+/g, " ").replace(/\s+/g, " ").trim();
  }

  // Streamed speech. West-4 makes speech at about real time (0.4-1.1x measured, slower when
  // it's busy), so the stream comes in barely ahead of playback. Holding back enough to never
  // run dry took 4-9 s before the first word. Instead: start almost at once, play straight
  // through, and when it's running short, wait at a natural pause (a breath between phrases,
  // where a bit more silence goes unnoticed), never in the middle of a word.
  //   START   seconds buffered before the first word, unless a phrase has already ended (an
  //           opener like "Got it." comes whole): ~ the second bit from west-4
  //   AHEAD   seconds that must be in past a pause to carry on through it (more when it's slow)
  //   QUIET / PAUSE  what counts as a pause: 20 ms frames this quiet, this long in a row
  // Measured on real replies: first word 2.3-2.5 s after the stream starts (1.3-1.4 s with a
  // short opener) instead of 4-9 s, no cut words, 1-3 pauses a reply stretched by up to ~0.8 s.
  const START = 0.7, AHEAD = 1.0, QUIET = 0.01, PAUSE = 0.12, LEAD = 0.3;
  function aheadFor(rate, lull) {       // made at `rate` x real time, in bursts up to `lull` s apart:
    const slow = rate > 0 ? 3.5 * (1 / rate - 1) + 0.3 : 0;   // a ~3.5 s phrase must not run dry
    return Math.min(8, Math.max(AHEAD, lull + 0.3, slow));
  }

  // 0.1s of silence: what a tap plays so iOS lets this element play later on its own
  const SILENCE = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQQAAACAgICA";

  window.ReadbackVoice = function (base, ui) {
    base = (base || "").replace(/\/$/, "");
    const v = { on: false, queue: [], last: null, waiting: null, abort: null, finish: null,
                once: false, wake: null };
    // iOS only starts audio input/output from a tap: one AudioContext, made + resumed by the
    // first tap (unlock), used for everything after (a new one made later stays suspended)
    const ctx = () => (v.ctx = v.ctx || new AudioContext());
    const player = new Audio();
    player.setAttribute("playsinline", "");

    const post = (path, body, ctype) => fetch(base + path, {
      method: "POST", headers: { "Content-Type": ctype || "application/json" },
      body: ctype ? body : JSON.stringify(body),
    });
    const log = (event, data) => post("/api/log", { event, ...data }).catch(() => {});

    function browserSay(text) {
      return new Promise(res => {
        if (!("speechSynthesis" in window)) return res();
        const u = new SpeechSynthesisUtterance(text);
        u.onend = u.onerror = () => res();
        speechSynthesis.speak(u);
      });
    }

    // The other voices (from the server); the browser's voice if that fails. A sentence at a
    // time, the next one made while this one plays, so it starts talking sooner.
    function chunks(text) {
      const parts = (text.match(/[^.!?]+(?:[.!?]+["')\]]*|$)\s*/g) || [text]).map(p => p.trim()).filter(Boolean);
      const out = [];
      for (const p of parts) {                     // tiny bits ("Okay.") ride with the next one
        if (out.length && out[out.length - 1].length < 25) out[out.length - 1] += " " + p;
        else out.push(p);
      }
      return out.length ? out : [text];
    }
    const audioFor = text => fetch(base + "/api/tts?text=" + encodeURIComponent(text))
      .then(r => r.ok ? r.blob() : Promise.reject()).then(b => URL.createObjectURL(b)).catch(() => null);

    // Chatterbox voices stream: raw 16-bit PCM as west-4 makes it, played back to back on the
    // shared AudioContext; when it's running short it waits at a pause (see START/AHEAD).
    // false = not streamed (another voice, server down, iOS audio not unlocked): use the
    // sentence-at-a-time path.
    async function sayStream(text, run) {
      const ac = ctx();
      if (ac.state !== "running" || !window.ReadableStream) return false;
      const abort = new AbortController(), t0 = performance.now();
      let r;
      try { r = await fetch(base + "/api/tts_stream?text=" + encodeURIComponent(text), { signal: abort.signal }); }
      catch { return false; }
      if (!r.ok || !r.body) return false;
      const rate = +(r.headers.get("X-Sample-Rate") || ((r.headers.get("Content-Type") || "").match(/rate=(\d+)/) || [])[1] || 24000);
      const reader = r.body.getReader(), playing = new Set();
      const stopAll = () => { abort.abort(); playing.forEach(s => { try { s.stop(); } catch {} }); };
      run.stopStream = stopAll;
      const FRAME = Math.round(rate * 0.02), MINQ = Math.ceil(PAUSE / 0.02), lead = LEAD * rate;
      // audio so far, from sample `from` on (what's been played and scanned is dropped as it grows)
      let pcm = new Float32Array(rate * 10), from = 0, got = 0, odd = null;
      let done = false, sent = 0, at = 0, started = false, firstMs = 0, gaps = 0, gapMs = 0, waits = 0, waitMs = 0;
      const stops = [];                              // sample offsets where a pause is under way, in order
      let next = 0, scanned = 0, quiet = 0;          // stops[next]: the first one past `sent`
      const made = [];                               // [when (s), audio made so far (s)], the last ~3 s
      let firstAt = 0, firstSecs = 0, lull = 0;     // when the first bit landed (+ how much), longest wait since
      const madeRate = () => {                       // the slower of lately and overall: a burst lies
        if (made.length < 2) return 0;
        const [ta, aa] = made[0], [tb, ab] = made[made.length - 1];
        if (tb - firstAt < 0.5 || tb - ta < 0.3) return 0;
        return Math.min((ab - aa) / (tb - ta), (ab - firstSecs) / (tb - firstAt));
      };
      const take = (bytes, n) => {                   // append n samples, dropping what's no longer needed
        if (got + n - from > pcm.length) {
          const keep = Math.min(sent, scanned);
          const big = new Float32Array(Math.max(pcm.length, 2 * (got + n - keep)));
          big.set(pcm.subarray(keep - from, got - from)); pcm = big; from = keep;
        }
        const dv = new DataView(bytes.buffer, bytes.byteOffset, n * 2);
        for (let i = 0; i < n; i++) pcm[got - from + i] = dv.getInt16(i * 2, true) / 32768;
        got += n;
      };
      const scan = () => {                           // find the pauses in what's come in
        for (; scanned + FRAME <= got; scanned += FRAME) {
          let e = 0;
          for (let i = scanned - from; i < scanned - from + FRAME; i++) e += pcm[i] * pcm[i];
          if (Math.sqrt(e / FRAME) < QUIET) {
            if (++quiet === MINQ && scanned > lead) stops.push(scanned - (MINQ - 3) * FRAME);   // 40 ms into it
          } else quiet = 0;
        }
      };
      const play = (to, fromPause) => {              // schedule samples sent..to, right after what's queued
        if (to <= sent) return;
        const now = ac.currentTime;
        if (!started) {
          at = now + 0.05; started = true;
          firstMs = performance.now() - t0; if (run.mark) run.mark(run.offset || 0);
        } else if (at < now) {                       // it had stopped: at a pause (waited) or mid-word (a gap)
          if (fromPause) { waits++; waitMs += (now - at) * 1000; } else { gaps++; gapMs += (now - at) * 1000; }
          at = now + 0.03;
        }
        const buf = ac.createBuffer(1, to - sent, rate);
        buf.getChannelData(0).set(pcm.subarray(sent - from, to - from));
        const src = ac.createBufferSource();
        src.buffer = buf;
        src.connect(ac.destination);
        src.start(at);
        at += buf.duration;
        playing.add(src);
        src.onended = () => playing.delete(src);
        sent = to;
        while (next < stops.length && stops[next] <= sent) next++;
      };
      let atPause = false, holdAt = -1;              // what's been sent ends at a pause; waiting there
      const pump = () => {
        if (!started && !(done || got >= START * rate || stops.length)) return;
        const ahead = aheadFor(madeRate(), lull) * rate;
        // ran dry mid-word anyway (west-4 slowed down): wait for a cushion before going on,
        // rather than playing each bit as it lands and stuttering
        if (started && holdAt < 0 && !atPause && at < ac.currentTime) holdAt = sent;
        if (holdAt >= 0) {                           // go on only with enough behind it
          if (!(done || got >= holdAt + ahead)) return;
          holdAt = -1;
        }
        // with no pause found yet, stop short of a quiet stretch that may turn into one
        const settled = done ? got : scanned - quiet * FRAME;
        for (;;) {
          const p = next < stops.length ? stops[next] : Infinity;
          if (p > got) {
            const to = Math.min(got, settled);
            if (to > sent) { play(to, atPause); atPause = false; }
            return;
          }
          play(p, atPause); atPause = true;
          if (!(done || got >= p + ahead)) { holdAt = p; return; }
        }
      };
      try {
        while (!run.cut) {
          const { value, done: end } = await reader.read();
          if (end) break;
          let bytes = value;
          if (odd) { bytes = new Uint8Array(odd.length + value.length); bytes.set(odd); bytes.set(value, odd.length); }
          odd = bytes.length % 2 ? bytes.slice(-1) : null;
          const n = bytes.length >> 1;
          if (!n) continue;
          take(bytes, n);
          const now = performance.now() / 1000;
          if (!firstAt) { firstAt = now; firstSecs = n / rate; }   // made before we were counting
          if (made.length) lull = Math.max(lull, now - made[made.length - 1][0]);
          made.push([now, got / rate]);
          while (made.length > 2 && now - made[0][0] > 3) made.shift();
          scan(); pump();
        }
      } catch (e) {                                  // aborted (cut short) or the stream dropped
        if (!run.cut) log("stream dropped", { got, chars: text.length, message: String(e && e.message || e) });
      }
      if (run.cut) { stopAll(); return true; }
      if (!got) return false;
      done = true; pump();                           // all made: play the rest
      log("stream", { chars: text.length, secs: +(got / rate).toFixed(1), first_ms: Math.round(firstMs),
                      gaps, gap_ms: Math.round(gapMs), waits, wait_ms: Math.round(waitMs) });
      await new Promise(res => {                     // until it's done playing (or cut short)
        const timer = setTimeout(res, Math.max(0, at - ac.currentTime) * 1000 + 50);
        run.stopStream = () => { stopAll(); clearTimeout(timer); res(); };
      });
      return true;
    }

    // One voice per page: the loop, a card's Play and the knob's SAY: lines all queue here and
    // go one at a time, never while the mic is listening. stop() drops what's still waiting.
    // What was said lately is kept so the same line isn't read twice (knob + feed).
    v.chain = Promise.resolve(); v.gen = 0; v.listening = null; v.recent = [];
    const key = text => clean(text.replace(/^[^:]{1,40}:\s*/, "")).replace(/^[a-z0-9-]+ (says|asks) /, "");
    function saidRecently(text) {
      const k = key(text), now = Date.now();
      v.recent = v.recent.filter(r => now - r.t < 180000);
      return !!k && v.recent.some(r => r.k === k || (k.length > 30 && (r.k.includes(k) || k.includes(r.k))));
    }
    function say(text) {
      const g = v.gen;
      v.recent.push({ k: key(text), t: Date.now() });   // counts as said once it's queued
      const p = v.chain.then(async () => {
        while (v.listening) await v.listening;
        if (g !== v.gen) return;
        await sayNow(text);
      });
      v.chain = p.catch(() => {});
      return v.chain;
    }

    // Barge-in: while it talks, "stop" / "quiet" (CUT) cuts it off -- or "quiet mode" /
    // "talk mode" flips the mode. Only with the mic already open (a conversation opened it):
    // asking for it here would pop iOS's prompt mid-sentence. Someone talking over the voice
    // (well above what the mic hears of the voice itself) is clipped, from just before they
    // started, and transcribed; only a stop word said on its own counts, and not when it's
    // the voice's own words around where it's reading (the mic hears the speaker too).
    function bargeIn(run, text) {
      const st = v.stream, ac = v.ctx;
      if (!st || !ac || ac.state !== "running" || !ac.createScriptProcessor ||
          !st.getAudioTracks().some(t => t.readyState === "live") || (ui.busy && ui.busy())) return () => {};
      const tracks = st.getAudioTracks();
      tracks.forEach(t => { t.enabled = true; });
      const src = ac.createMediaStreamSource(st), proc = ac.createScriptProcessor(2048, 1, 1), sink = ac.createGain();
      sink.gain.value = 0;                                // (a processor only runs when it's wired out)
      src.connect(proc); proc.connect(sink); sink.connect(ac.destination);
      const rate = ac.sampleRate, blockMs = 2048 / rate * 1000, ringMax = Math.ceil(500 / blockMs);
      let ring = [], clip = null, floor = 0, n = 0, loudMs = 0, quietMs = 0, busy = false, done = false, restUntil = 0;
      proc.onaudioprocess = e => {
        if (done || !run.since) return;                   // not making sound yet: nothing to learn
        const x = new Float32Array(e.inputBuffer.getChannelData(0));
        let sum = 0; for (const s of x) sum += s * s;
        const rms = Math.sqrt(sum / x.length);
        if (n < 12) { floor = (floor * n + rms) / (n + 1); n++; return; }     // ~0.5 s of it talking: what it hears of itself + the cab
        const loud = rms > Math.max(0.03, floor * 3);
        if (!loud && !clip) floor = floor * 0.97 + rms * 0.03;
        if (clip) {
          clip.push(x);
          quietMs = loud ? 0 : quietMs + blockMs;
          if (quietMs > 600 || clip.length * blockMs > 2500) { const c = clip; clip = null; heardOver(c); }
          return;
        }
        ring.push(x); if (ring.length > ringMax) ring.shift();
        loudMs = loud ? loudMs + blockMs : 0;
        if (loudMs >= 200 && !busy && performance.now() > restUntil) { clip = ring; ring = []; quietMs = 0; }
      };
      async function heardOver(blocks) {
        busy = true;
        try {
          const r = await post("/api/transcribe", wav(blocks, rate), "audio/wav");
          const said = r.ok ? ((await r.json()).text || "") : "";
          if (done || !clean(said)) return;
          const { cut, mode, own } = bargeVerdict(said, text, run.where());
          log("barge", { said, cut, own });
          if (!cut) { restUntil = performance.now() + 1500; return; }
          if (mode) post("/api/settings", { mode }).catch(() => {});
          if (v.sayDone) v.sayDone();
        } catch { restUntil = performance.now() + 3000; }
        finally { busy = false; }
      }
      return () => {
        done = true; proc.onaudioprocess = null;
        try { src.disconnect(); proc.disconnect(); sink.disconnect(); } catch {}
        tracks.forEach(t => { t.enabled = false; });      // muted again (listen() turns it back on)
      };
    }

    // Float32 blocks -> a 16 kHz-ish 16-bit WAV (small enough for the truck's uplink)
    function wav(blocks, rate) {
      const step = Math.max(1, Math.round(rate / 16000)), out = rate / step;
      const total = blocks.reduce((s, b) => s + Math.ceil(b.length / step), 0);
      const buf = new DataView(new ArrayBuffer(44 + total * 2));
      const str = (o, s) => { for (let i = 0; i < s.length; i++) buf.setUint8(o + i, s.charCodeAt(i)); };
      str(0, "RIFF"); buf.setUint32(4, 36 + total * 2, true); str(8, "WAVEfmt ");
      buf.setUint32(16, 16, true); buf.setUint16(20, 1, true); buf.setUint16(22, 1, true);
      buf.setUint32(24, out, true); buf.setUint32(28, out * 2, true); buf.setUint16(32, 2, true);
      buf.setUint16(34, 16, true); str(36, "data"); buf.setUint32(40, total * 2, true);
      let o = 44;
      for (const b of blocks) for (let i = 0; i < b.length; i += step, o += 2)
        buf.setInt16(o, Math.max(-1, Math.min(1, b[i])) * 32767, true);
      return new Blob([buf.buffer], { type: "audio/wav" });
    }

    async function sayNow(text) {
      // where: how far into `text` it's got (chars), for barge-in's "is that its own words?"
      const run = { cut: false, at: 0, since: 0 };
      run.mark = at => { run.at = at; run.since = performance.now(); };
      run.where = () => run.since ? run.at + (performance.now() - run.since) / 1000 / 0.056 : 0;   // measured 0.051-0.060 s/char
      let stopPlay = () => {};
      v.sayDone = () => { run.cut = true; stopPlay(); if (run.stopStream) run.stopStream(); };   // a button press / stop cuts it short
      const unbarge = bargeIn(run, text);
      try { await sayAll(text, run, f => { stopPlay = f; }); }
      finally { unbarge(); v.sayDone = null; }
    }

    async function sayAll(text, run, setStop) {
      // one stream, as-is: the server pieces it for west-4, and may have started this exact
      // text already (its head start). Past 2000 chars ("more"): a few, back to back.
      const pieces = text.length <= 2000 ? [text] : [];
      if (!pieces.length) for (const s of chunks(text)) {
        if (pieces.length && (pieces[pieces.length - 1] + " " + s).length <= 1800) pieces[pieces.length - 1] += " " + s;
        else pieces.push(s.slice(0, 1800));
      }
      let streamed = false, offset = 0;
      for (const p of pieces) {
        if (run.cut) break;
        run.offset = offset;
        if (!(await sayStream(p, run))) break;
        streamed = true; offset += p.length + 1;
      }
      if (streamed || run.cut) return;
      const setPlay = setStop;
      const parts = chunks(text);
      let next = audioFor(parts[0]), offset2 = 0;
      for (let i = 0; i < parts.length && !run.cut; i++) {
        const url = await next;
        next = i + 1 < parts.length ? audioFor(parts[i + 1]) : null;
        if (run.cut) { if (url) URL.revokeObjectURL(url); break; }
        run.mark(offset2); offset2 += parts[i].length + 1;
        if (!url) { await browserSay(parts[i]); continue; }
        await new Promise(res => {
          setPlay(() => { player.pause(); res(); });
          player.onended = player.onerror = () => res();
          player.src = url;
          player.play().catch(() => res());
        });
        URL.revokeObjectURL(url);
      }
      if (next) next.then(u => u && URL.revokeObjectURL(u));
    }

    function beep() {
      return new Promise(res => {
        try {
          const ac = ctx();
          if (ac.state !== "running") return res();
          const o = ac.createOscillator(), g = ac.createGain();
          o.frequency.value = 880; g.gain.value = 0.12;
          o.connect(g).connect(ac.destination); o.start();
          setTimeout(() => { o.stop(); o.disconnect(); res(); }, 120);
        } catch { res(); }
      });
    }

    // Record until you stop talking (or tap). "" = you said nothing.
    // One mic, kept: iOS asks "allow microphone?" on every new request, so it's opened once
    // and only muted between turns (closed when you stop voice).
    async function mic() {
      if (v.stream && v.stream.getAudioTracks().some(t => t.readyState === "live")) {
        v.stream.getAudioTracks().forEach(t => { t.enabled = true; });
        return v.stream;
      }
      v.stream = await navigator.mediaDevices.getUserMedia(
        { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      return v.stream;
    }
    function releaseMic() {
      if (v.stream) v.stream.getTracks().forEach(t => t.stop());
      v.stream = null;
    }

    // waitMs: how long to wait for you to start talking before giving up on this one
    async function listen(waitMs = 20000) {
      await v.chain;                             // nothing still talking when the mic opens
      let done;
      v.listening = new Promise(r => { done = r; });
      try { return await listenNow(waitMs); }
      finally { v.listening = null; done(); }
    }

    async function listenNow(waitMs) {
      const stream = await mic();
      const mime = MediaRecorder.isTypeSupported("audio/mp4") ? "audio/mp4" : "audio/webm";
      const rec = new MediaRecorder(stream, { mimeType: mime }), chunks = [];
      rec.ondataavailable = e => chunks.push(e.data);
      const ac = ctx();
      if (ac.state !== "running") await Promise.race([ac.resume(), new Promise(r => setTimeout(r, 600))]);
      if (ac.state !== "running") {        // started without a tap (a new answer landed): ask for one
        log("needs tap", { state: ac.state });
        ui.state("Tap to answer", "The phone needs a tap before it can listen", "listening");
        await new Promise(r => { v.tapped = r; });
        v.tapped = null;
        if (!v.on) { stream.getAudioTracks().forEach(t => { t.enabled = false; }); return ""; }
      }
      const an = ac.createAnalyser(); an.fftSize = 1024;
      const src = ac.createMediaStreamSource(stream);
      src.connect(an);
      const buf = new Float32Array(an.fftSize);
      rec.start(250);
      const t0 = Date.now();
      let floor = 0, n = 0, started = 0, quietSince = 0, peak = 0, how = "";
      const spoke = await new Promise(res => {
        const end = (ok, why) => { clearInterval(tick); how = why; res(ok); };
        const tick = setInterval(() => {
          an.getFloatTimeDomainData(buf);
          let sum = 0; for (const x of buf) sum += x * x;
          const rms = Math.sqrt(sum / buf.length), now = Date.now();
          peak = Math.max(peak, rms);
          if (now - t0 < 300) { floor += rms; n++; return; }          // room noise first
          // a quiet room needs 2.5x its noise; a loud cab (road noise ~0.15) only 1.5x, or
          // speech never clears the bar and it times out waiting for you
          const f = floor / Math.max(n, 1);
          const loud = rms > Math.max(0.01, f * (f > 0.05 ? 1.5 : 2.5));
          if (!started) {
            if (loud) started = now;
            else if (now - t0 > waitMs) end(false, "no speech");      // waited for your call
          } else {
            if (loud) quietSince = 0; else if (!quietSince) quietSince = now;
            if (quietSince && now - quietSince > 1200) end(true, "pause");
            else if (now - started > 45000) end(true, "max length");
          }
        }, 50);
        v.abort = () => end(false, "aborted");
        v.finish = () => end(true, "tap");                              // done talking
      });
      v.abort = v.finish = null;
      await new Promise(r => { rec.onstop = r; rec.stop(); });
      stream.getAudioTracks().forEach(t => { t.enabled = false; });   // muted till the next turn
      src.disconnect();
      const blob = new Blob(chunks, { type: mime });
      log("listened", { how, ms: Date.now() - t0, peak: +peak.toFixed(4), floor: +(floor / Math.max(n, 1)).toFixed(4),
                        bytes: blob.size, mime });
      if (!spoke || !v.on) return "";
      const r = await post("/api/transcribe", blob, mime);
      if (!r.ok) throw new Error("speech to text is down");
      const text = (await r.json()).text || "";
      log("heard", { text });
      return text;
    }

    function heard(it) {
      if (it.heard) return;
      it.heard = true;
      post("/api/heard", { ids: [it.id] }).catch(() => {});
      if (ui.heard) ui.heard(it);
    }

    // answer a prompt: {choice: yes|always|no} or {option: n} or {text: your words}
    async function answer(it, how, label) {
      ui.state(`Sending → ${who(it)}`, label, "sending");
      try {
        const r = await post("/api/answer", { session_id: it.session_id, ...how });
        if (!r.ok) return say(`Couldn't: ${(await r.json()).error || "it failed"}.`);
      } catch { return say("The laptop didn't answer."); }
      if (how.choice !== "no") expectAnswer(it.session_id);
      return say(how.choice === "no" ? `Told ${who(it)} no.` : how.choice ? "Approved." : `Told ${who(it)}.`);
    }

    // read one, and that's it: it never listens on its own (no beep, no mic) -- he says when he
    // talks. read=false: he asked to answer it (a tap, the knob, a button): take his call on it.
    async function converse(it, read) {
      v.last = it;
      if (read) {
        v.typed = null;                  // a press left over from the last one isn't for this one
        ui.state(`${who(it)} says`, it.summary, "reading");
        await say(spoken(it));
        heard(it);
        if (!v.typed) return;            // a button pressed while it read ("yes", "repeat"): take it
      }
      const blocked = it.kind === "blocked";
      // answered on the laptop while we're on it: drop it
      let gone = false;
      const watch = blocked && setInterval(() => {
        fetch(base + "/api/prompt?session_id=" + encodeURIComponent(it.session_id)).then(r => r.json()).then(d => {
          if (d.open || gone) return;
          gone = true;
          player.pause();
          if (v.abort) v.abort();
        }).catch(() => {});
      }, 2000);
      try { await takeAnswers(); } finally { if (watch) clearInterval(watch); }
      if (gone && v.on) { ui.state(who(it), "Answered on the laptop", "reading"); await say("Answered already."); }
      return;

      async function takeAnswers() {
        const options = it.options || [];
        const permission = blocked && /^yes\b/i.test(options[0] || "yes");
        while (v.on) {
          ui.state(`Listening → ${who(it)}`, permission ? `Yes, no, always, or say what to do instead (tap when done)`
                                : blocked ? `Pick a number, or just say your answer (tap when done)`
                                        : `Your reply goes to ${who(it)}. Or say skip, repeat, more, stop. Tap when done.`,
                   "listening");
          let text = "";
          if (!v.typed) {
            await beep();
            try { text = await listen(blocked ? 20000 : 8000); }   // only a question waits long
            catch (e) { log("error", { message: String(e && e.message || e) }); if (v.on) await say("I couldn't hear that. " + (e.message || "")); return; }
          }
          const button = !!v.typed;
          if (v.typed) { text = v.typed; v.typed = null; }   // a button instead of your voice
          if (!v.on || gone) return;
          if (!text) { if (blocked) await say("Didn't hear anything. Moving on."); return; }
          const mode = modeCommand(text);
          if (mode) {                                    // "quiet mode": the server's event hushes it
            await say(mode === "talk" ? "Talk mode." : "Quiet mode. I'll only answer what you ask.");
            post("/api/settings", { mode }).catch(() => {});
            return;
          }
          const c = command(text);
          if (c === "skip") return;
          if (c === "stop") { stop(true); await say("Voice off."); return; }
          if (c === "repeat") { ui.state(who(it), it.summary, "reading"); await say(spoken(it)); if (button) return; continue; }
          if (c === "explain") {                         // plainer, from the whole reply
            ui.state(who(it), "Explaining", "reading");
            let plainer = "";
            try {
              const r = await post("/api/explain", { id: it.id });
              if (r.ok) plainer = (await r.json()).text || "";
            } catch {}
            await say(plainer || plainText(it.text).slice(0, 600) || spoken(it));
            if (button) return;            // he used a button, not the mic: don't open it for him
            continue;
          }
          if (!blocked && thanks(text)) { heard(it); return; }   // ("ok" on a prompt is a yes)
          if (c === "more") {
            const full = plainText(it.text);
            ui.state(who(it), "Reading the whole reply", "reading");
            await say(full.length > 1500 ? full.slice(0, 1500) + ". That's the first part, the rest is on the screen."
                                         : full || "There's nothing more.");
            if (button) return;
            continue;
          }
          if (blocked) {
            const choice = permission ? yesNo(text) : null;
            if (choice) { await answer(it, { choice }, choice); return; }
            const n = options.length ? pickOption(text, options) : 0;
            if (n) { await answer(it, { option: n }, options[n - 1]); return; }
            // your own words -- but a garbled one-word clip ("ушes,") must never decline anything
            if (/[^\x00-\x7F‘’“”—–…]/.test(text) || clean(text).split(" ").length < 3) {
              await say(`I heard: ${text}. Say yes, no, or tell it what to do instead.`);
              continue;
            }
            await answer(it, { text }, `“${text}”`);
            return;
          }
          ui.state(`Sending → ${who(it)}`, `“${text}”`, "sending");
          let err = "", to = who(it), via = "";
          try {
            // only the text goes up: the server picks the target (goblin tmux, or herdr as the fallback)
            const r = await post("/api/send", { session_id: it.session_id, text });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) err = d.error || "it failed"; else to = d.to || to;   // voice may route it to the main session
            if (r.ok) { expectAnswer(d.session_id || it.session_id, text); via = sentVia(d); }
          } catch { err = "the laptop didn't answer"; }
          if (via) ui.state(`Sent → ${to}`, via, "sending");
          await say(err ? `Couldn't send that: ${err}.` : `Sent to ${to}.`);
          return;
        }
      }
    }

    // you asked a session something: its next reply is the answer (read even in Quiet)
    // (called for live arrivals only, so anything after the ask is newer: no clock compare --
    // the kiosk's and the laptop's clocks needn't agree). With `said`, it has to be the turn
    // that started with those words, not the end of the one before.
    function expectAnswer(sid, said) { v.awaiting = { sid: sid || null, said: clean(said || "").slice(0, 40), at: Date.now() }; }
    function wantsAnswer(it) {
      const a = v.awaiting;
      if (!a || !it || it.kind === "you" || Date.now() - a.at > 1800000) return false;
      if (a.sid ? a.sid !== it.session_id : it.quiet) return false;   // null: the main session (not quiet)
      if (a.said && it.prompt && !clean(it.prompt).includes(a.said)) return false;
      v.awaiting = null;
      return true;
    }

    async function loop() {
      while (v.on) {
        let it = v.queue.shift(), read = true;
        if (!it) {
          if (v.once) break;
          ui.state("Waiting", v.last ? `New ones get read as they land. Tap to talk to ${v.last.project}.`
                                     : "New ones get read as they land.", "waiting");
          it = await new Promise(r => { v.waiting = r; });
          v.waiting = null;
          if (!v.on || !it) break;
          if (it === "talk") { it = v.last; read = false; if (!it) continue; }
        }
        await converse(it, read);
      }
      stop();
    }

    async function begin(once) {
      v.on = true; v.once = once;
      try { v.wake = await navigator.wakeLock?.request("screen"); } catch {}
    }

    function stop(release) {
      player.pause();
      if (v.sayDone) v.sayDone();          // silence, even outside a conversation (a card's Play)
      if (release) releaseMic();
      if (v.tapped) v.tapped();
      if ("speechSynthesis" in window) speechSynthesis.cancel();
      v.gen++;                             // drop anything still queued to be said
      if (!v.on && !v.wake) return;
      v.on = false;
      v.queue = [];
      v.typed = null;
      if (v.abort) v.abort();
      if (v.waiting) v.waiting(null);
      try { v.wake?.release(); } catch {}
      v.wake = null;
      if (ui.done) ui.done();
    }

    return {
      get on() { return v.on; },
      get last() { return v.last; },
      spoken,
      speak: say,
      saidRecently,
      unlock() { ctx().resume().catch(() => {}); player.src = SILENCE; player.play().catch(() => {}); },
      // quiet items (other sessions, while voice is only for the main one) aren't voiced on
      // their own -- only when asked for (a card's press: once)
      async start(items, opts = {}) {
        if (!opts.once) items = items.filter(i => !i.quiet);
        if (v.on) { items.forEach(i => this.incoming(i)); return; }
        if (!items.length && !opts.greet) return;
        await begin(!!opts.once);
        v.queue = [...items];
        if (opts.greet) await say(items.length ? `${items.length} new.` : "Nothing new yet.");
        loop();
      },
      async reply(item) {
        if (v.on) { if (v.waiting) v.waiting("talk"); return; }
        await begin(true);
        v.last = item;
        await converse(item, false);
        stop();
      },
      incoming(item, asked) {                                    // asked: the answer you're waiting on
        if (!v.on || (item.quiet && !asked)) return;
        if (v.waiting) v.waiting(item); else v.queue.push(item);
      },
      press(words) {
        if (!v.on) return;
        v.typed = words;
        if (v.abort) v.abort();                                  // listening: use this instead
        else if (v.sayDone) {                                    // reading: stop and take it
          player.pause();
          if ("speechSynthesis" in window) speechSynthesis.cancel();
          v.sayDone();
        } else if (v.waiting) v.waiting("talk");                 // after a reply: it's for that one
      },
      expectAnswer,
      wantsAnswer,
      // a tap: cut it off (while talking), done talking (while listening), or talk to the last
      // one (while waiting)
      tap() {
        if (v.tapped) { ctx().resume(); v.tapped(); }
        else if (v.sayDone) v.sayDone();
        else if (v.finish) v.finish();
        else if (v.waiting) v.waiting("talk");
      },
      stop,
    };
  };
  window.ReadbackVoice.modeCommand = modeCommand;
  window.ReadbackVoice.sentVia = sentVia;
  window.ReadbackVoice.bargeVerdict = bargeVerdict;
})();
