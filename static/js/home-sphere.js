/* UniSphere — page d'accueil : sphère académique + explorateur de hiérarchie.
   Données réelles injectées par la vue (json_script #campus-data). */
(function () {
  const dataEl = document.getElementById("campus-data");
  if (!dataEl) return;
  const campus = JSON.parse(dataEl.textContent || "[]");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Catégoriel par département (ordre fixe, palette validée — mode sombre).
  const DEPT_DARK = ["#3987e5", "#d95926", "#199e70", "#c98500"];

  // ───────────────────────── Sphère ─────────────────────────
  const canvas = document.getElementById("uh-sphere");
  const tip = document.getElementById("uh-tip");
  if (canvas && canvas.getContext) initSphere();

  function initSphere() {
    const ctx = canvas.getContext("2d");
    const nodes = [];
    campus.forEach((dept, di) => {
      dept.classes.forEach((cl) => {
        cl.modules.forEach((m) => {
          nodes.push({ ...m, dept: di, deptName: dept.name, cls: cl.code, clsLabel: cl.label });
        });
      });
    });
    const N = nodes.length;
    if (!N) return;

    // Points de Fibonacci : l'ordre (département → classe) regroupe les modules
    // d'un même département en bandes contiguës sur la sphère.
    const golden = Math.PI * (3 - Math.sqrt(5));
    nodes.forEach((n, i) => {
      const y = 1 - (i / Math.max(1, N - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const t = golden * i;
      n.x = Math.cos(t) * r;
      n.y = y;
      n.z = Math.sin(t) * r;
      n.size = 3 + Math.min(n.chapters.length, 6) * 0.55;
    });

    // Liens : modules consécutifs d'une même classe (constellations).
    const links = [];
    for (let i = 1; i < N; i++) {
      if (nodes[i].cls === nodes[i - 1].cls) links.push([i - 1, i]);
    }

    // Poussière : un grain par chapitre réel, sur une coque extérieure.
    const dust = [];
    let seed = 7;
    const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    nodes.forEach((n) => {
      n.chapters.forEach(() => {
        const u = rand() * 2 - 1;
        const a = rand() * Math.PI * 2;
        const rr = Math.sqrt(1 - u * u);
        const k = 1.08 + rand() * 0.16;
        dust.push({ x: Math.cos(a) * rr * k, y: u * k, z: Math.sin(a) * rr * k, dept: n.dept });
      });
    });

    const active = new Set(campus.map((_, i) => i));
    let rotY = 0.6, rotX = -0.32, velY = reduceMotion ? 0 : 0.0022, velX = 0;
    let W = 0, H = 0, R = 0, dpr = 1;
    let hover = -1, dragging = false, lastX = 0, lastY = 0, moved = 0;
    let visible = true, entrance = reduceMotion ? 1 : 0;
    const projected = new Array(N);

    function resize() {
      const rect = canvas.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = rect.width; H = rect.height;
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
      R = Math.min(W, H) * 0.38;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw();
    }

    function project(p) {
      const cy = Math.cos(rotY), sy = Math.sin(rotY);
      const cx = Math.cos(rotX), sx = Math.sin(rotX);
      let x = p.x * cy - p.z * sy;
      let z = p.x * sy + p.z * cy;
      let y = p.y * cx - z * sx;
      z = p.y * sx + z * cx;
      const persp = 2.6 / (2.6 + z);
      const s = R * entrance;
      return { sx: W / 2 + x * s * persp, sy: H / 2 + y * s * persp, z, persp };
    }

    function alphaFor(z) { return 0.25 + 0.75 * ((1 - z) / 2); } // devant = opaque

    function draw() {
      ctx.clearRect(0, 0, W, H);
      // halo
      const g = ctx.createRadialGradient(W / 2, H / 2, R * 0.1, W / 2, H / 2, R * 1.35);
      g.addColorStop(0, "rgba(91,92,226,0.20)");
      g.addColorStop(1, "rgba(91,92,226,0)");
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);

      // contour de la sphère
      ctx.beginPath();
      ctx.arc(W / 2, H / 2, R * entrance * 1.0, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(199,200,255,0.10)";
      ctx.lineWidth = 1;
      ctx.stroke();

      // poussière (chapitres)
      dust.forEach((d) => {
        const p = project(d);
        const on = active.has(d.dept);
        ctx.globalAlpha = (on ? 0.5 : 0.12) * alphaFor(p.z) * 0.6;
        ctx.fillStyle = DEPT_DARK[d.dept % 4];
        ctx.fillRect(p.sx, p.sy, 1.4, 1.4);
      });

      for (let i = 0; i < N; i++) projected[i] = project(nodes[i]);
      const hoverCls = hover >= 0 ? nodes[hover].cls : null;

      // liens
      links.forEach(([a, b]) => {
        const na = nodes[a];
        const on = active.has(na.dept);
        const pa = projected[a], pb = projected[b];
        const hl = hoverCls && na.cls === hoverCls;
        ctx.globalAlpha = hl ? 0.9 : (on ? 0.22 : 0.05) * alphaFor((pa.z + pb.z) / 2);
        ctx.strokeStyle = hl ? "#ffffff" : DEPT_DARK[na.dept % 4];
        ctx.lineWidth = hl ? 1.6 : 1;
        ctx.beginPath();
        ctx.moveTo(pa.sx, pa.sy);
        ctx.lineTo(pb.sx, pb.sy);
        ctx.stroke();
      });

      // nœuds, du fond vers l'avant
      const order = [...Array(N).keys()].sort((a, b) => projected[b].z - projected[a].z);
      order.forEach((i) => {
        const n = nodes[i], p = projected[i];
        const on = active.has(n.dept);
        const isHover = i === hover;
        const sameCls = hoverCls && n.cls === hoverCls;
        const r = n.size * p.persp * (isHover ? 1.7 : sameCls ? 1.25 : 1);
        ctx.globalAlpha = on ? alphaFor(p.z) : 0.1;
        ctx.beginPath();
        ctx.arc(p.sx, p.sy, r + 2, 0, Math.PI * 2); // anneau de surface (2px)
        ctx.fillStyle = "#16182a";
        ctx.fill();
        ctx.beginPath();
        ctx.arc(p.sx, p.sy, r, 0, Math.PI * 2);
        ctx.fillStyle = DEPT_DARK[n.dept % 4];
        ctx.fill();
        if (isHover || sameCls) {
          ctx.globalAlpha = 1;
          ctx.lineWidth = isHover ? 2 : 1;
          ctx.strokeStyle = "#ffffff";
          ctx.stroke();
        }
      });
      ctx.globalAlpha = 1;
    }

    function frame() {
      if (!visible) return;
      if (entrance < 1) entrance = Math.min(1, entrance + 0.025);
      if (!dragging) {
        rotY += velY;
        rotX += velX;
        velX *= 0.94;
        // au survol, la sphère se pose pour qu'on puisse lire ; sinon rotation de croisière
        const base = reduceMotion || hover >= 0 ? 0 : 0.0022;
        velY += (base - velY) * (hover >= 0 ? 0.12 : 0.02);
        rotX = Math.max(-1.2, Math.min(1.2, rotX));
      }
      draw();
      if (hover >= 0 && !dragging) showTip(hover);
      requestAnimationFrame(frame);
    }

    function pick(mx, my) {
      let best = -1, bestD = 18 * 18;
      for (let i = 0; i < N; i++) {
        const p = projected[i];
        if (!p || p.z > 0.35 || !active.has(nodes[i].dept)) continue; // face avant
        const dx = p.sx - mx, dy = p.sy - my, d = dx * dx + dy * dy;
        if (d < bestD) { bestD = d; best = i; }
      }
      return best;
    }

    function showTip(i) {
      if (i < 0) { tip.hidden = true; return; }
      const n = nodes[i], p = projected[i];
      tip.innerHTML = "";
      const code = document.createElement("span");
      code.className = "uh-tip-code";
      const dot = document.createElement("i");
      dot.style.background = DEPT_DARK[n.dept % 4];
      code.append(dot, `${n.code} · ${n.cls}`);
      const title = document.createElement("strong");
      title.textContent = n.title;
      const meta = document.createElement("small");
      meta.textContent = `${n.deptName} · ${n.chapters.length} chapitre${n.chapters.length > 1 ? "s" : ""} · ${n.hours} h`;
      tip.append(code, title, meta);
      tip.style.left = `${p.sx}px`;
      tip.style.top = `${p.sy}px`;
      tip.hidden = false;
    }

    const local = (e) => {
      const r = canvas.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    };

    canvas.addEventListener("pointerdown", (e) => {
      dragging = true; moved = 0;
      [lastX, lastY] = [e.clientX, e.clientY];
      canvas.setPointerCapture(e.pointerId);
      canvas.classList.add("is-dragging");
    });
    canvas.addEventListener("pointermove", (e) => {
      if (dragging) {
        const dx = e.clientX - lastX, dy = e.clientY - lastY;
        moved += Math.abs(dx) + Math.abs(dy);
        velY = dx * 0.005; velX = dy * 0.005;
        rotY += velY; rotX += velX;
        [lastX, lastY] = [e.clientX, e.clientY];
        tip.hidden = true;
        if (reduceMotion) draw();
        return;
      }
      const [mx, my] = local(e);
      const h = pick(mx, my);
      if (h !== hover) {
        hover = h;
        canvas.classList.toggle("is-pointing", h >= 0 && !!nodes[h].url);
        if (reduceMotion) draw();
      }
      showTip(hover);
    });
    const endDrag = (e) => {
      if (!dragging) return;
      dragging = false;
      canvas.classList.remove("is-dragging");
      if (moved < 5) {
        const [mx, my] = local(e);
        const h = pick(mx, my);
        if (h >= 0 && nodes[h].url) window.location.href = nodes[h].url;
      }
    };
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);
    canvas.addEventListener("pointerleave", () => {
      hover = -1; tip.hidden = true;
      canvas.classList.remove("is-pointing");
      if (reduceMotion) draw();
    });

    document.querySelectorAll("#uh-legend .uh-legend-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const d = Number(btn.dataset.dept);
        const on = btn.getAttribute("aria-pressed") === "true";
        // garder au moins un département actif
        if (on && active.size === 1) return;
        btn.setAttribute("aria-pressed", on ? "false" : "true");
        on ? active.delete(d) : active.add(d);
        if (reduceMotion) draw();
      });
    });

    if ("ResizeObserver" in window) new ResizeObserver(resize).observe(canvas);
    else window.addEventListener("resize", resize);
    resize();

    if ("IntersectionObserver" in window) {
      new IntersectionObserver(([e]) => {
        const was = visible;
        visible = e.isIntersecting && !document.hidden;
        if (visible && !was && !reduceMotion) requestAnimationFrame(frame);
      }).observe(canvas);
    }
    document.addEventListener("visibilitychange", () => {
      const was = visible;
      visible = !document.hidden;
      if (visible && !was && !reduceMotion) requestAnimationFrame(frame);
    });
    if (!reduceMotion) requestAnimationFrame(frame);
    else draw();
  }

  // ───────────────────────── Explorateur ─────────────────────────
  const explorer = document.getElementById("uh-explorer");
  if (explorer) initExplorer();

  function initExplorer() {
    const lists = {
      dept: document.getElementById("uh-depts"),
      cls: document.getElementById("uh-classes"),
      mod: document.getElementById("uh-modules"),
    };
    const detail = document.getElementById("uh-detail");
    const mine = explorer.dataset.studentClass || "";
    const sel = { d: 0, c: 0, m: 0 };

    // Étudiant : ouvrir directement sa classe.
    if (mine) {
      campus.forEach((d, di) => d.classes.forEach((c, ci) => {
        if (c.code === mine) { sel.d = di; sel.c = ci; }
      }));
    }

    function item({ label, sub, count, slot, current, tag }, onPick) {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.className = "uh-item";
      if (current) b.setAttribute("aria-current", "true");
      if (slot !== undefined) {
        const s = document.createElement("span");
        s.className = "uh-swatch";
        s.dataset.slot = String(slot % 4);
        s.setAttribute("aria-hidden", "true");
        b.append(s);
      }
      const main = document.createElement("span");
      main.className = "uh-item-main";
      main.textContent = label;
      if (sub) {
        const small = document.createElement("small");
        small.textContent = sub;
        main.append(small);
      }
      b.append(main);
      if (tag) {
        const t = document.createElement("span");
        t.className = "uh-mine";
        t.textContent = tag;
        b.append(t);
      }
      if (count !== undefined) {
        const c = document.createElement("span");
        c.className = "uh-item-count";
        c.textContent = count;
        b.append(c);
      }
      b.addEventListener("click", onPick);
      li.append(b);
      return li;
    }

    function fill(list, items) {
      list.classList.remove("uh-col-enter");
      list.replaceChildren(...items);
      void list.offsetWidth; // relance l'animation d'entrée
      list.classList.add("uh-col-enter");
    }

    function render(level) {
      const dept = campus[sel.d];
      if (!dept) {
        detail.innerHTML = '<p class="uh-empty">Aucun module publié pour le moment.</p>';
        return;
      }
      if (level <= 0) {
        fill(lists.dept, campus.map((d, i) => item({
          label: d.name.replace(/^Département\s+/i, ""),
          count: d.classes.length,
          slot: i,
          current: i === sel.d,
        }, () => { sel.d = i; sel.c = 0; sel.m = 0; render(0); })));
      }
      const cls = dept.classes[sel.c];
      if (level <= 1) {
        fill(lists.cls, dept.classes.map((c, i) => item({
          label: c.code,
          sub: c.label.replace(/^\S+\s+—\s+/, ""),
          count: c.modules.length,
          current: i === sel.c,
          tag: c.code === mine ? "Ma classe" : "",
        }, () => { sel.c = i; sel.m = 0; render(1); })));
      }
      const mod = cls && cls.modules[sel.m];
      if (level <= 2 && cls) {
        fill(lists.mod, cls.modules.map((m, i) => item({
          label: m.title,
          sub: m.code,
          count: m.chapters.length,
          current: i === sel.m,
        }, () => { sel.m = i; render(2); })));
      }
      renderDetail(mod, cls);
    }

    function renderDetail(mod, cls) {
      detail.replaceChildren();
      if (!mod) {
        detail.innerHTML = '<p class="uh-empty">Choisissez un module.</p>';
        return;
      }
      const code = document.createElement("p");
      code.className = "uh-detail-code";
      code.textContent = `${mod.code} · ${cls.code}`;
      const h = document.createElement("h4");
      h.className = "uh-detail-title";
      h.textContent = mod.title;
      detail.append(code, h);
      if (mod.summary) {
        const p = document.createElement("p");
        p.className = "uh-detail-summary";
        p.textContent = mod.summary;
        detail.append(p);
      }
      const ol = document.createElement("ol");
      ol.className = "uh-timeline";
      mod.chapters.forEach((t, i) => {
        const li = document.createElement("li");
        li.style.animationDelay = `${i * 70}ms`;
        const n = document.createElement("span");
        n.textContent = i + 1;
        li.append(n, t);
        ol.append(li);
      });
      if (!mod.chapters.length) {
        const li = document.createElement("li");
        li.textContent = "Chapitres en préparation.";
        ol.append(li);
      }
      detail.append(ol);
      const meta = document.createElement("div");
      meta.className = "uh-detail-meta";
      const chips = [`${mod.chapters.length} chapitre${mod.chapters.length > 1 ? "s" : ""}`, `${mod.hours} h`];
      chips.forEach((c) => {
        const s = document.createElement("span");
        s.className = "uh-chip";
        s.textContent = c;
        meta.append(s);
      });
      if (mod.url) {
        const a = document.createElement("a");
        a.href = mod.url;
        a.className = "btn btn-primary btn-sm";
        a.textContent = "Ouvrir le module →";
        meta.append(a);
      }
      detail.append(meta);
    }

    render(0);
  }
})();
