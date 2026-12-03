/* Academic Studio — « Carte de la classe » : les modules gravitent autour de la classe.
   Données réelles : #class-map-data (vue back_course_list). */
(function () {
  const dataEl = document.getElementById("class-map-data");
  const svg = document.getElementById("mc-map-svg");
  if (!dataEl || !svg) return;
  const mods = JSON.parse(dataEl.textContent || "[]");
  if (!mods.length) return;

  const NS = "http://www.w3.org/2000/svg";
  const tip = document.getElementById("mc-map-tip");
  const stage = document.getElementById("mc-map-stage");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const W = 1000, H = 440, CX = W / 2, CY = H / 2;
  const level = svg.dataset.level || "";

  const el = (name, attrs = {}, parent) => {
    const n = document.createElementNS(NS, name);
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
    if (parent) parent.append(n);
    return n;
  };

  // Orbites : une ellipse jusqu'à 10 modules, deux au-delà (intérieure / extérieure).
  const twoRings = mods.length > 10;
  const positions = mods.map((m, i) => {
    const ring = twoRings ? i % 2 : 0;
    const count = twoRings ? Math.ceil(mods.length / 2) : mods.length;
    const idx = twoRings ? Math.floor(i / 2) : i;
    // peu de modules : on part de la gauche pour occuper la largeur
    const start = count <= 3 ? Math.PI : -Math.PI / 2;
    const a = start + (idx / count) * Math.PI * 2 + (ring ? Math.PI / count : 0);
    const rx = twoRings ? (ring ? 420 : 270) : 380;
    const ry = twoRings ? (ring ? 180 : 112) : 162;
    return { x: CX + Math.cos(a) * rx, y: CY + Math.sin(a) * ry };
  });

  const defs = el("defs", {}, svg);
  const grad = el("radialGradient", { id: "mc-core-grad", cx: "35%", cy: "30%", r: "80%" }, defs);
  el("stop", { offset: "0%", "stop-color": "#8b8cf6" }, grad);
  el("stop", { offset: "100%", "stop-color": "#4338ca" }, grad);

  // ellipses d'orbite
  const orbits = twoRings ? [[270, 112], [420, 180]] : [[380, 162]];
  orbits.forEach(([rx, ry]) => el("ellipse", { cx: CX, cy: CY, rx, ry, class: "mc-orbit" }, svg));

  const spokes = el("g", { class: "mc-spokes" }, svg);
  const nodesLayer = el("g", { class: "mc-nodes" }, svg);

  // cœur : la classe
  const core = el("g", { class: "mc-core" }, svg);
  el("circle", { cx: CX, cy: CY, r: 58, class: "mc-core-halo" }, core);
  el("circle", { cx: CX, cy: CY, r: 46, fill: "url(#mc-core-grad)" }, core);
  const coreText = el("text", { x: CX, y: CY - 2, class: "mc-core-code", "text-anchor": "middle" }, core);
  coreText.textContent = level;
  const coreSub = el("text", { x: CX, y: CY + 17, class: "mc-core-sub", "text-anchor": "middle" }, core);
  coreSub.textContent = `${mods.length} module${mods.length > 1 ? "s" : ""}`;

  const nodes = mods.map((m, i) => {
    const p = positions[i];
    const r = Math.min(30, 19 + m.chapters * 1.6);
    const spoke = el("line", {
      x1: CX, y1: CY, x2: p.x, y2: p.y,
      class: `mc-spoke${m.state === "published" ? " is-live" : ""}`,
    }, spokes);

    const a = el("a", {
      href: m.url,
      class: "mc-node",
      "data-state": m.state,
      "data-id": String(m.id),
      "aria-label": `${m.code} — ${m.title} · ${m.state_label} · préparation ${m.ready} %`,
    }, nodesLayer);
    const g = el("g", { class: "mc-node-float" }, a);
    g.style.animationDelay = `${(i % 7) * -0.9}s`;
    el("circle", { r: r + 7, class: "mc-node-ring-track" }, g);
    const ring = el("circle", { r: r + 7, class: "mc-node-ring", pathLength: 100 }, g);
    ring.style.strokeDasharray = `${m.ready} 100`;
    el("circle", { r, class: "mc-node-body" }, g);
    const t = el("text", { class: "mc-node-code", "text-anchor": "middle", y: 4 }, g);
    t.textContent = m.code;

    // entrée : depuis le cœur vers l'orbite
    if (reduceMotion) {
      a.style.transform = `translate(${p.x}px, ${p.y}px)`;
    } else {
      a.style.transform = `translate(${CX}px, ${CY}px) scale(0.2)`;
      a.style.opacity = "0";
      a.style.transitionDelay = `${120 + i * 55}ms`;
      spoke.style.transitionDelay = `${120 + i * 55}ms`;
    }
    return { m, a, spoke, p, r };
  });

  if (!reduceMotion) {
    svg.classList.add("is-entering");
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      requestAnimationFrame(() => {
        svg.classList.remove("is-entering");
        nodes.forEach(({ a, p }) => {
          a.style.transform = `translate(${p.x}px, ${p.y}px)`;
          a.style.opacity = "";
        });
      });
    }, { threshold: 0.2 });
    io.observe(svg);
  }

  // infobulle
  function show(n) {
    const { m, a } = n;
    tip.replaceChildren();
    const head = document.createElement("p");
    head.className = "mc-tip-head";
    const st = document.createElement("span");
    st.className = "mc-tip-state";
    st.dataset.state = m.state;
    st.textContent = m.state_label;
    head.append(`${m.code}`, st);
    const title = document.createElement("strong");
    title.textContent = m.title;
    const facts = document.createElement("dl");
    [["Chapitres", m.chapters], ["Ressources", m.resources], ["Quiz", m.quizzes], ["Étudiants", m.students]]
      .forEach(([k, v]) => {
        const d = document.createElement("div");
        const dt = document.createElement("dt"); dt.textContent = k;
        const dd = document.createElement("dd"); dd.textContent = v;
        d.append(dt, dd); facts.append(d);
      });
    const bar = document.createElement("div");
    bar.className = "mc-tip-ready";
    bar.innerHTML = `<span>Préparation du contenu</span><b>${m.ready}%</b><i><em style="width:${m.ready}%"></em></i>`;
    tip.append(head, title, facts, bar);

    const sr = stage.getBoundingClientRect();
    const nr = a.getBoundingClientRect();
    tip.style.left = `${nr.left + nr.width / 2 - sr.left}px`;
    tip.style.top = `${nr.top - sr.top}px`;
    tip.hidden = false;
    nodes.forEach((o) => o.spoke.classList.toggle("is-focus", o === n));
    svg.classList.add("has-focus");
    a.classList.add("is-focus");
  }
  function hide() {
    tip.hidden = true;
    svg.classList.remove("has-focus");
    nodes.forEach((o) => { o.spoke.classList.remove("is-focus"); o.a.classList.remove("is-focus"); });
  }
  nodes.forEach((n) => {
    n.a.addEventListener("mouseenter", () => show(n));
    n.a.addEventListener("focus", () => show(n));
    n.a.addEventListener("mouseleave", hide);
    n.a.addEventListener("blur", hide);
  });

  // synchronisation avec la recherche et les filtres de la grille
  const applyFilter = (visibleIds) => {
    nodes.forEach(({ a, spoke, m }) => {
      const on = visibleIds.has(String(m.id));
      a.classList.toggle("is-dim", !on);
      spoke.classList.toggle("is-dim", !on);
    });
  };
  document.addEventListener("mc:filter", (e) => applyFilter(e.detail));
  applyFilter(new Set(
    [...document.querySelectorAll("#mod-grid .studio-course-card")]
      .filter((c) => !c.hidden).map((c) => c.dataset.courseId)
  ));

  // réduire / déplier (préférence locale, facultative)
  const toggle = document.getElementById("mc-map-toggle");
  const KEY = "unisphere-class-map-collapsed";
  const setCollapsed = (c) => {
    stage.hidden = c;
    toggle.setAttribute("aria-expanded", c ? "false" : "true");
    toggle.textContent = c ? "Afficher la carte" : "Réduire";
  };
  try { setCollapsed(localStorage.getItem(KEY) === "1"); } catch (_) { /* stockage indisponible */ }
  toggle?.addEventListener("click", () => {
    const c = !stage.hidden;
    setCollapsed(c);
    try { localStorage.setItem(KEY, c ? "1" : "0"); } catch (_) { /* ignore */ }
  });
})();
