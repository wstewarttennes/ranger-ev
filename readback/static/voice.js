/* Readback conversation loop, shared by the phone app (index.html) and the truck kiosk
 * (ranger-dashboard knob.js loads it from the readback server).
 *
 * It goes through what's new one at a time: reads it (Kokoro voice from the server, the
 * browser's own voice if that's down), beeps, and waits for your call. What you say goes to
 * that agent (Claude session, via herdr on the laptop). A permission prompt takes yes / no /
 * always. Say "skip" / "repeat" / "more" / "stop" instead of an answer. Tap the screen when
 * you're done talking to send right away.
 *
 *   const v = ReadbackVoice(base, { state(title, detail, cls), done(), heard(item) })
 *   v.unlock()                 call from a tap: iOS only plays audio a tap allowed once
 *   v.start(items, { once, greet })   once: end when the queue is empty instead of waiting
 *   v.reply(item)              take an answer to this one (no reading first)
 *   v.incoming(item)           a new answer landed: read it (now, or after the current one)
 *   v.speak(text)              just say something (Promise)
 *   v.press(words)             a button: same as saying it ("yes", "skip", "2"...), cuts reading short
 *   v.tap(); v.stop(); v.on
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
    let s = (it.summary || "").trim();
    if (!/[.?!]$/.test(s)) s += ".";
    return `${who(it)}: ${s}`;                                  // always says who's talking
  }

  function plainText(t) {
    return (t || "").replace(/```[\s\S]*?```/g, " ").replace(/`([^`]*)`/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replace(/https?:\/\/\S+/g, "a link")
      .replace(/[*_#>|]+/g, " ").replace(/\s+/g, " ").trim();
  }

  // Streamed speech: start playing once what's buffered will last until the rest is made.
  // West-4 makes speech at roughly real time (0.4-1.1x measured, slower when it's busy), so
  // playing each bit the moment it lands runs dry every second or two: the choppy voice.
  //   queued  seconds of audio waiting to play   left  seconds still to be made (estimated)
  //   rate    seconds of audio made per second lately (0 = don't know yet)
  //   lull    the longest wait between two bits so far: it comes in bursts ~1.5 s apart
  // Gapless if queued >= time to make the rest - time to play it = left * (1/rate - 1),
  // plus a lull's worth, since the next bit can always be a whole lull away.
  const MAX_RATE = 0.95;                // west-4 never beat ~1.05x: trusting a fast start made gaps
  const SECS_PER_CHAR = 0.065;          // measured 0.051-0.060 s of speech per character: a bit high is safe
  function streamReady(queued, left, rate, lull) {
    if (!rate) return false;
    return queued >= Math.max(0, left * (1 / rate - 1)) + Math.max(0.5, lull + 0.3);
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
    // shared AudioContext, held back just long enough not to run dry (streamReady). false =
    // not streamed (another voice, server down, iOS audio not unlocked): use the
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
      const est = Math.max(1, text.length * SECS_PER_CHAR);
      let at = 0, got = 0, odd = null, pending = [], held = 0, started = false, firstMs = 0, gaps = 0, gapMs = 0;
      const made = [];                               // [when (s), audio made so far (s)], the last ~3 s
      let firstAt = 0, firstSecs = 0, lull = 0;     // when the first bit landed (+ how much it was), longest wait since
      const madeRate = () => {                       // the slower of lately and overall: a burst lies
        if (made.length < 2) return 0;
        const [ta, aa] = made[0], [tb, ab] = made[made.length - 1];
        if (tb - firstAt < 0.5 || tb - ta < 0.3) return 0;
        return Math.min((ab - aa) / (tb - ta), (ab - firstSecs) / (tb - firstAt), MAX_RATE);
      };
      const flush = () => {                          // play what's been held, back to back
        if (!started) { at = Math.max(at, ac.currentTime + 0.05); started = true; if (!firstMs) firstMs = performance.now() - t0; }
        for (const buf of pending) {
          const src = ac.createBufferSource();
          src.buffer = buf;
          src.connect(ac.destination);
          src.start(at);
          at += buf.duration;
          playing.add(src);
          src.onended = () => playing.delete(src);
        }
        pending = []; held = 0;
      };
      try {
        while (!run.cut) {
          const { value, done } = await reader.read();
          if (done) break;
          let bytes = value;
          if (odd) { bytes = new Uint8Array(odd.length + value.length); bytes.set(odd); bytes.set(value, odd.length); }
          odd = bytes.length % 2 ? bytes.slice(-1) : null;
          const n = bytes.length >> 1;
          if (!n) continue;
          const pcm = new DataView(bytes.buffer, bytes.byteOffset, n * 2);
          const buf = ac.createBuffer(1, n, rate), ch = buf.getChannelData(0);
          for (let i = 0; i < n; i++) ch[i] = pcm.getInt16(i * 2, true) / 32768;
          got += n;
          const now = performance.now() / 1000;
          if (!firstAt) { firstAt = now; firstSecs = n / rate; }   // made before we were counting
          if (made.length) lull = Math.max(lull, now - made[made.length - 1][0]);
          made.push([now, got / rate]);
          while (made.length > 2 && now - made[0][0] > 3) made.shift();
          if (started && at < ac.currentTime) {      // ran dry anyway: hold again till it's safe
            gaps++; gapMs += (ac.currentTime - at) * 1000;
            started = false;
          }
          pending.push(buf); held += buf.duration;
          const queued = held + (started ? at - ac.currentTime : 0);
          if (started || streamReady(queued, Math.max(0, est - got / rate), madeRate(), lull)) flush();
        }
      } catch (e) {                                  // aborted (cut short) or the stream dropped
        if (!run.cut) log("stream dropped", { got, chars: text.length, message: String(e && e.message || e) });
      }
      if (run.cut) { stopAll(); return true; }
      if (!got) return false;
      flush();                                       // all made: play whatever's still held
      log("stream", { chars: text.length, secs: +(got / rate).toFixed(1), first_ms: Math.round(firstMs),
                      gaps, gap_ms: Math.round(gapMs) });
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

    async function sayNow(text) {
      const run = { cut: false };
      let stopPlay = () => {};
      v.sayDone = () => { run.cut = true; stopPlay(); if (run.stopStream) run.stopStream(); };   // a button press / stop cuts it short
      // the stream takes ~1000 chars at most: longer ("more") goes as a few pieces back to back
      // as-is when it fits: the server may have started this exact text already (its head start)
      const pieces = text.length <= 900 ? [text] : [];
      if (!pieces.length) for (const s of chunks(text)) {
        if (pieces.length && (pieces[pieces.length - 1] + " " + s).length <= 900) pieces[pieces.length - 1] += " " + s;
        else pieces.push(s.slice(0, 900));
      }
      let streamed = false;
      for (const p of pieces) {
        if (run.cut) break;
        if (!(await sayStream(p, run))) break;
        streamed = true;
      }
      if (streamed || run.cut) { v.sayDone = null; return; }
      const parts = chunks(text);
      let next = audioFor(parts[0]);
      for (let i = 0; i < parts.length && !run.cut; i++) {
        const url = await next;
        next = i + 1 < parts.length ? audioFor(parts[i + 1]) : null;
        if (run.cut) { if (url) URL.revokeObjectURL(url); break; }
        if (!url) { await browserSay(parts[i]); continue; }
        await new Promise(res => {
          stopPlay = () => { player.pause(); res(); };
          player.onended = player.onerror = () => res();
          player.src = url;
          player.play().catch(() => res());
        });
        URL.revokeObjectURL(url);
      }
      if (next) next.then(u => u && URL.revokeObjectURL(u));
      v.sayDone = null;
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
      return say(how.choice === "no" ? `Told ${who(it)} no.` : how.choice ? "Approved." : `Told ${who(it)}.`);
    }

    // read one (or not), then wait for your call on it
    async function converse(it, read) {
      v.last = it;
      v.typed = null;                    // a press left over from the last one isn't for this one
      if (read) {
        ui.state(`${who(it)} says`, it.summary, "reading");
        await say(spoken(it));
        heard(it);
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
          if (v.typed) { text = v.typed; v.typed = null; }   // a button instead of your voice
          if (!v.on || gone) return;
          if (!text) { if (blocked) await say("Didn't hear anything. Moving on."); return; }
          const c = command(text);
          if (c === "skip") return;
          if (c === "stop") { stop(true); await say("Voice off."); return; }
          if (c === "repeat") { ui.state(who(it), it.summary, "reading"); await say(spoken(it)); continue; }
          if (c === "explain") {                         // plainer, from the whole reply
            ui.state(who(it), "Explaining", "reading");
            let plainer = "";
            try {
              const r = await post("/api/explain", { id: it.id });
              if (r.ok) plainer = (await r.json()).text || "";
            } catch {}
            await say(plainer || plainText(it.text).slice(0, 600) || spoken(it));
            continue;
          }
          if (!blocked && thanks(text)) { heard(it); return; }   // ("ok" on a prompt is a yes)
          if (c === "more") {
            const full = plainText(it.text);
            ui.state(who(it), "Reading the whole reply", "reading");
            await say(full.length > 1500 ? full.slice(0, 1500) + ". That's the first part, the rest is on the screen."
                                         : full || "There's nothing more.");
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
          let err = "", to = who(it);
          try {
            const r = await post("/api/send", { session_id: it.session_id, text });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) err = d.error || "it failed"; else to = d.to || to;   // voice may route it to the main session
          } catch { err = "the laptop didn't answer"; }
          await say(err ? `Couldn't send that: ${err}.` : `Sent to ${to}.`);
          return;
        }
      }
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
      incoming(item) {
        if (!v.on || item.quiet) return;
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
        }
      },
      // a tap: done talking (while listening), or talk to the last one (while waiting)
      tap() {
        if (v.tapped) { ctx().resume(); v.tapped(); }
        else if (v.finish) v.finish();
        else if (v.waiting) v.waiting("talk");
      },
      stop,
    };
  };
})();
