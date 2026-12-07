/* Musique de concentration — ambiance douce générée en direct (Web Audio), sans fichier audio.
   - nappes d'accords lentes (Ré majeur, 4 accords qui tournent), clochettes pentatoniques rares,
     léger souffle filtré, réverbération ;
   - démarre à l'ouverture de la plateforme (au premier clic si le navigateur bloque le son) ;
   - activée / désactivée par le bouton « note de musique », choix et volume mémorisés ;
   - la progression d'accords continue d'une page à l'autre (pas de redémarrage brutal). */
(function () {
  "use strict";
  const KEY = "us-ambient";
  const VOL_KEY = "us-ambient-volume";
  const EPOCH_KEY = "us-ambient-epoch";
  const CHORD_SECONDS = 11;
  // Accords (notes MIDI) : Dmaj9 · Bm9 · Gmaj7(9) · Asus2
  const CHORDS = [
    [50, 57, 61, 64, 66],
    [47, 54, 57, 61, 62],
    [43, 50, 54, 59, 64],
    [45, 52, 59, 64, 66],
  ];
  const BELLS = [74, 76, 78, 81, 83, 86, 88, 90]; // Ré majeur pentatonique, aigu
  const hz = (m) => 440 * Math.pow(2, (m - 69) / 12);

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* navigation privée */ } },
  };
  let enabled = store.get(KEY, "on") === "on";
  let volume = parseFloat(store.get(VOL_KEY, "0.45"));
  if (!(volume >= 0 && volume <= 1)) volume = 0.45;

  let ctx = null, master = null, wet = null, dry = null, timers = [], running = false;

  /* ─── Moteur audio ─── */
  function impulse(seconds) {
    const rate = ctx.sampleRate, len = Math.floor(rate * seconds);
    const buf = ctx.createBuffer(2, len, rate);
    for (let c = 0; c < 2; c++) {
      const d = buf.getChannelData(c);
      for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3);
    }
    return buf;
  }
  function build() {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return false;
    ctx = new AC();
    master = ctx.createGain();
    master.gain.value = 0;
    const comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -20;
    comp.ratio.value = 3;
    master.connect(comp).connect(ctx.destination);
    dry = ctx.createGain(); dry.gain.value = 0.55; dry.connect(master);
    const verb = ctx.createConvolver(); verb.buffer = impulse(5);
    wet = ctx.createGain(); wet.gain.value = 0.75;
    wet.connect(verb).connect(master);
    return true;
  }
  function out(node, send) {
    node.connect(dry);
    const s = ctx.createGain(); s.gain.value = send; node.connect(s).connect(wet);
  }

  function padNote(midi, t0, dur, gain) {
    const env = ctx.createGain();
    env.gain.setValueAtTime(0, t0);
    env.gain.linearRampToValueAtTime(gain, t0 + 3.5);
    env.gain.setValueAtTime(gain, t0 + dur - 1);
    env.gain.linearRampToValueAtTime(0, t0 + dur + 4);
    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.value = 900;
    filter.Q.value = 0.4;
    const lfo = ctx.createOscillator(), lfoGain = ctx.createGain();
    lfo.frequency.value = 0.05 + Math.random() * 0.05;
    lfoGain.gain.value = 350;
    lfo.connect(lfoGain).connect(filter.frequency);
    const pan = ctx.createStereoPanner ? ctx.createStereoPanner() : null;
    if (pan) pan.pan.value = Math.random() * 1.2 - 0.6;
    [["sine", 0], ["triangle", 5], ["sine", -6]].forEach(([type, cents]) => {
      const o = ctx.createOscillator();
      o.type = type;
      o.frequency.value = hz(midi);
      o.detune.value = cents;
      o.connect(filter);
      o.start(t0);
      o.stop(t0 + dur + 4.2);
    });
    filter.connect(env);
    if (pan) { env.connect(pan); out(pan, 0.6); } else out(env, 0.6);
    lfo.start(t0);
    lfo.stop(t0 + dur + 4.2);
  }

  function bell(t0) {
    const m = BELLS[Math.floor(Math.random() * BELLS.length)];
    const o = ctx.createOscillator(), o2 = ctx.createOscillator(), env = ctx.createGain();
    o.type = "sine"; o.frequency.value = hz(m);
    o2.type = "sine"; o2.frequency.value = hz(m) * 2.01;
    const g2 = ctx.createGain(); g2.gain.value = 0.18;
    env.gain.setValueAtTime(0, t0);
    env.gain.linearRampToValueAtTime(0.05, t0 + 0.02);
    env.gain.exponentialRampToValueAtTime(0.0001, t0 + 4.5);
    o.connect(env); o2.connect(g2).connect(env);
    out(env, 1.4);
    o.start(t0); o2.start(t0); o.stop(t0 + 4.6); o2.stop(t0 + 4.6);
  }

  function air() {
    // Souffle doux (bruit brun filtré), en boucle
    const len = ctx.sampleRate * 4, buf = ctx.createBuffer(1, len, ctx.sampleRate), d = buf.getChannelData(0);
    let last = 0;
    for (let i = 0; i < len; i++) { last = (last + 0.02 * (Math.random() * 2 - 1)) / 1.02; d[i] = last * 3.2; }
    const src = ctx.createBufferSource(); src.buffer = buf; src.loop = true;
    const f = ctx.createBiquadFilter(); f.type = "lowpass"; f.frequency.value = 420;
    const g = ctx.createGain(); g.gain.value = 0.05;
    src.connect(f).connect(g); out(g, 0.3);
    src.start();
    return src;
  }

  let airSrc = null;
  function epoch() {
    let e = parseFloat(sessionStorage.getItem(EPOCH_KEY) || "");
    if (!e) { e = Date.now(); try { sessionStorage.setItem(EPOCH_KEY, String(e)); } catch (x) { /* */ } }
    return e;
  }
  function schedule() {
    const elapsed = (Date.now() - epoch()) / 1000;
    let index = Math.floor(elapsed / CHORD_SECONDS);
    const offset = elapsed - index * CHORD_SECONDS;
    const playChord = (i, when, length) => {
      CHORDS[i % CHORDS.length].forEach((m, n) => padNote(m, when, length, n === 0 ? 0.05 : 0.032));
    };
    // Accord en cours (le reste de sa durée), puis les suivants
    playChord(index, ctx.currentTime + 0.05, Math.max(4, CHORD_SECONDS - offset + 1));
    let next = ctx.currentTime + (CHORD_SECONDS - offset);
    const tick = () => {
      if (!running) return;
      index += 1;
      playChord(index, next, CHORD_SECONDS + 1);
      next += CHORD_SECONDS;
      timers.push(setTimeout(tick, (next - ctx.currentTime - 2) * 1000));
    };
    timers.push(setTimeout(tick, (next - ctx.currentTime - 2) * 1000));
    const bells = () => {
      if (!running) return;
      bell(ctx.currentTime + 0.05);
      if (Math.random() < 0.35) bell(ctx.currentTime + 0.4 + Math.random() * 0.5);
      timers.push(setTimeout(bells, 3500 + Math.random() * 5500));
    };
    timers.push(setTimeout(bells, 2500));
  }

  function level() { return 0.32 * volume; }
  async function start(firstLaunch) {
    if (!ctx && !build()) return false;
    try { await ctx.resume(); } catch (e) { /* bloqué par le navigateur */ }
    if (ctx.state !== "running") return false;
    if (running) return true;
    running = true;
    airSrc = air();
    schedule();
    const t = ctx.currentTime;
    master.gain.cancelScheduledValues(t);
    master.gain.setValueAtTime(master.gain.value, t);
    master.gain.linearRampToValueAtTime(level(), t + (firstLaunch ? 4 : 1.5));
    return true;
  }
  function stop() {
    running = false;
    timers.forEach(clearTimeout);
    timers = [];
    if (!ctx) return;
    const t = ctx.currentTime;
    master.gain.cancelScheduledValues(t);
    master.gain.setValueAtTime(master.gain.value, t);
    master.gain.linearRampToValueAtTime(0, t + 0.8);
    const c = ctx;
    setTimeout(() => {
      if (running) return;
      try { if (airSrc) airSrc.stop(); } catch (e) { /* déjà arrêté */ }
      airSrc = null;
      c.close();
      if (ctx === c) ctx = null;
    }, 900);
  }

  /* ─── Interface ─── */
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function ui() {
    let host = document.querySelector("[data-ambient]");
    if (!host) {
      host = document.createElement("div");
      host.className = "amb is-floating";
      host.setAttribute("data-ambient", "");
      document.body.appendChild(host);
    }
    host.classList.add("amb");
    host.innerHTML =
      '<button type="button" class="amb-btn" data-amb-toggle aria-pressed="false">' +
      '<span class="amb-eq" aria-hidden="true"><i></i><i></i><i></i><i></i></span>' +
      '<svg class="amb-ico" aria-hidden="true" viewBox="0 0 24 24"><path d="M9 18V5.5l11-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/></svg>' +
      '<span class="amb-off" aria-hidden="true"></span>' +
      '<span class="us-sr" data-amb-label></span></button>' +
      '<div class="amb-pop" role="group" aria-label="Musique de concentration">' +
      '<p class="amb-title">Musique de concentration</p>' +
      '<p class="amb-state" data-amb-state></p>' +
      '<label class="amb-vol"><span>Volume</span><input type="range" min="0" max="100" step="1" data-amb-vol></label>' +
      "</div>";
    return host;
  }

  function init() {
    const host = ui();
    const btn = host.querySelector("[data-amb-toggle]");
    const label = host.querySelector("[data-amb-label]");
    const state = host.querySelector("[data-amb-state]");
    const vol = host.querySelector("[data-amb-vol]");
    vol.value = Math.round(volume * 100);
    if (reduce) host.classList.add("is-still");

    function render(waiting) {
      host.classList.toggle("is-on", enabled && running);
      host.classList.toggle("is-waiting", enabled && !running);
      btn.setAttribute("aria-pressed", enabled ? "true" : "false");
      label.textContent = enabled ? "Couper la musique de concentration" : "Activer la musique de concentration";
      btn.title = enabled ? "Musique : activée (cliquer pour couper)" : "Musique : désactivée (cliquer pour activer)";
      state.textContent = !enabled ? "Désactivée" : running ? "En lecture · ambiance calme" : waiting ? "Démarre au premier clic sur la page" : "Démarrage…";
    }

    function armFirstGesture() {
      const go = async (e) => {
        if (e && host.contains(e.target)) return; // le bouton gère lui-même ce cas
        document.removeEventListener("pointerdown", go, true);
        document.removeEventListener("keydown", go, true);
        if (enabled && !running) { await start(true); render(); }
      };
      document.addEventListener("pointerdown", go, true);
      document.addEventListener("keydown", go, true);
    }

    btn.addEventListener("click", async () => {
      if (enabled && !running) { await start(true); render(); return; } // en attente du premier clic
      enabled = !enabled;
      store.set(KEY, enabled ? "on" : "off");
      if (enabled) await start(false); else stop();
      render();
    });
    vol.addEventListener("input", () => {
      volume = vol.value / 100;
      store.set(VOL_KEY, String(volume));
      if (ctx && running) master.gain.setTargetAtTime(level(), ctx.currentTime, 0.1);
    });

    render(true);
    if (enabled) {
      const launch = !sessionStorage.getItem(EPOCH_KEY);
      start(launch).then((ok) => { render(!ok); if (!ok) armFirstGesture(); });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
