/* UniSphere — IA des espaces étudiant et admin (binômes, recherche d'utilisateurs, sécurité).
 * Le texte renvoyé par l'IA est toujours inséré en textContent (jamais en HTML). */
(function () {
  if (window.__uaAssist) return;
  window.__uaAssist = true;
  const csrf = () =>
    (document.querySelector("[name=csrfmiddlewaretoken]") || {}).value ||
    (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "";
  async function post(url, data) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" },
      body: new URLSearchParams(data || {}),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || "L’assistant n’a pas pu répondre. Réessayez.");
    return d;
  }
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const src = (s) => el("span", "ua-ai-src " + (s === "ia" ? "is-ia" : "is-auto"), s === "ia" ? "✨ Généré par l’IA" : "⚙️ Analyse automatique");
  const list = (items) => {
    const ul = el("ul", "ua-ai-list");
    (items || []).forEach((t) => ul.appendChild(el("li", null, t)));
    return ul;
  };
  async function busy(btn, task) {
    const label = btn.textContent;
    btn.disabled = true;
    btn.textContent = "⏳ L’IA réfléchit…";
    try { await task(); } finally { btn.disabled = false; btn.textContent = label; }
  }
  const showError = (box, e) => { box.hidden = false; box.replaceChildren(el("p", "ua-ai-error", "❌ " + e.message)); };

  // 1) Binômes d'étude : message d'invitation personnalisé
  document.querySelectorAll("[data-ai-invite]").forEach((btn) => {
    const form = btn.closest("form");
    const area = form.querySelector("textarea[name=message]");
    const why = form.querySelector("[data-ai-why]");
    btn.addEventListener("click", () => busy(btn, async () => {
      try {
        const d = await post(btn.dataset.aiInvite);
        area.hidden = false;
        area.value = d.message || "";
        why.hidden = false;
        why.replaceChildren(src(d.source), el("span", null, " " + (d.why || "")));
        area.focus();
      } catch (e) { showError(why, e); }
    }));
  });

  // 2) Espace binôme : objectif → tâches
  document.querySelectorAll("[data-ai-plan]").forEach((box) => {
    const btn = box.querySelector("[data-ai-run]");
    const out = box.querySelector("[data-ai-out]");
    const objective = box.querySelector("[name=ai_objective]");
    const deadline = box.querySelector("[name=ai_deadline]");
    const prio = { 1: "🔴 Haute", 2: "🟡 Normale", 3: "⚪ Basse" };
    btn.addEventListener("click", () => {
      if ((objective.value || "").trim().length < 4) { objective.focus(); return; }
      busy(btn, async () => {
        try {
          const d = await post(box.dataset.aiPlan, { objective: objective.value, deadline: deadline.value });
          const ul = el("ul", "ua-ai-tasks");
          (d.tasks || []).forEach((t, i) => {
            const li = el("li");
            const label = el("label");
            const cb = el("input");
            cb.type = "checkbox";
            cb.checked = true;
            cb.dataset.i = i;
            const date = new Date(t.due_date + "T12:00:00");
            label.append(cb, el("span", "ua-ai-task-title", t.title),
              el("small", "ua-ai-task-meta", `${prio[t.priority] || ""} · 📅 ${date.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" })}`));
            li.appendChild(label);
            ul.appendChild(li);
          });
          const add = el("button", "btn btn-sm btn-primary", "➕ Ajouter les tâches cochées");
          add.type = "button";
          add.addEventListener("click", () => busy(add, async () => {
            const chosen = [...ul.querySelectorAll("input:checked")].map((c) => d.tasks[c.dataset.i]);
            if (!chosen.length) return;
            const r = await post(box.dataset.aiPlan, { action: "add", tasks: JSON.stringify(chosen) });
            if (r.added) { location.hash = "tasks"; location.reload(); }
          }));
          const parts = [src(d.source), ul];
          if (d.tip) parts.push(el("p", "ua-ai-tip", "💡 " + d.tip));
          parts.push(add);
          out.hidden = false;
          out.replaceChildren(...parts);
        } catch (e) { showError(out, e); }
      });
    });
  });

  // 3) Console admin : recherche d'utilisateurs en langage naturel
  document.querySelectorAll("[data-ai-search]").forEach((form) => {
    const input = form.querySelector("[name=ai_query]");
    const out = form.querySelector("[data-ai-out]");
    const btn = form.querySelector("button");
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      if ((input.value || "").trim().length < 3) { input.focus(); return; }
      busy(btn, async () => {
        try {
          const d = await post(form.dataset.aiSearch, { query: input.value });
          out.hidden = false;
          out.replaceChildren(src(d.source), el("span", null, " Filtres : " + d.explanation));
          sessionStorage.setItem("ua-ai-search", JSON.stringify({ q: input.value, explanation: d.explanation, source: d.source }));
          location.href = d.url;
        } catch (e) { showError(out, e); }
      });
    });
    const last = JSON.parse(sessionStorage.getItem("ua-ai-search") || "null");
    if (last) {
      sessionStorage.removeItem("ua-ai-search");
      input.value = last.q;
      out.hidden = false;
      out.replaceChildren(src(last.source), el("span", null, " Filtres appliqués : " + last.explanation));
    }
  });

  // 4) Centre de sécurité : analyse IA
  document.querySelectorAll("[data-ai-security]").forEach((box) => {
    const btn = box.querySelector("[data-ai-run]");
    const out = box.querySelector("[data-ai-out]");
    btn.addEventListener("click", () => busy(btn, async () => {
      try {
        const d = await post(box.dataset.aiSecurity);
        const lvl = el("span", "ua-ai-level lvl-" + (d.level || "faible").normalize("NFD").replace(/[̀-ͯ]/g, ""), "Niveau de risque : " + d.level);
        out.hidden = false;
        out.replaceChildren(src(d.source), lvl, el("p", "ua-ai-summary", d.summary),
          el("h4", null, "Constats"), list(d.findings), el("h4", null, "Actions recommandées"), list(d.actions));
      } catch (e) { showError(out, e); }
    }));
  });
})();
