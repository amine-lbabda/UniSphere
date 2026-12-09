/* UniSphere — IA de l'espace enseignant (analyse étudiant, annonces, synthèse de classe).
 * Le texte renvoyé par l'IA est toujours inséré en textContent (jamais en HTML). */
(function () {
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
  const sourceTag = (src) =>
    el("span", "ts-ai-src " + (src === "ia" ? "is-ia" : "is-auto"), src === "ia" ? "✨ Généré par l’IA" : "⚙️ Analyse automatique");
  const list = (items) => {
    const ul = el("ul", "ts-ai-list");
    (items || []).forEach((t) => ul.appendChild(el("li", null, t)));
    return ul;
  };
  async function run(btn, out, task) {
    const label = btn.textContent;
    btn.disabled = true;
    btn.textContent = "⏳ L’IA réfléchit…";
    out.hidden = false;
    out.replaceChildren(el("p", "ts-ai-loading", "Analyse en cours…"));
    try {
      await task();
    } catch (e) {
      out.replaceChildren(el("p", "ts-ai-error", "❌ " + e.message));
    } finally {
      btn.disabled = false;
      btn.textContent = label.startsWith("↻") ? label : "↻ Relancer";
    }
  }

  // 1) Fiche étudiant : analyse + brouillon de message
  document.querySelectorAll("[data-ai-student]").forEach((box) => {
    const btn = box.querySelector("[data-ai-run]");
    const out = box.querySelector("[data-ai-out]");
    btn.addEventListener("click", () => run(btn, out, async () => {
      const d = await post(box.dataset.aiStudent);
      const frag = [sourceTag(d.source), el("p", "ts-ai-summary", d.summary)];
      if (d.explanation) frag.push(el("p", "ts-ai-why", d.explanation));
      frag.push(el("h4", null, "Actions conseillées"), list(d.actions));
      if (d.message) {
        frag.push(el("h4", null, "Brouillon de message à l’étudiant"));
        const msg = el("blockquote", "ts-ai-msg", d.message);
        const use = el("button", "btn btn-secondary btn-sm", "✍️ Utiliser ce message");
        use.type = "button";
        use.addEventListener("click", () => {
          const area = document.querySelector(".ts-encourage textarea");
          if (!area) return;
          area.value = d.message;
          area.scrollIntoView({ behavior: "smooth", block: "center" });
          area.focus();
        });
        frag.push(msg, use);
      }
      out.replaceChildren(...frag);
    }));
  });

  // 2) Annonces : rédaction à partir de quelques mots
  document.querySelectorAll("[data-ai-announce]").forEach((box) => {
    const btn = box.querySelector("[data-ai-run]");
    const out = box.querySelector("[data-ai-out]");
    const idea = box.querySelector("[name=ai_idea]");
    btn.addEventListener("click", () => {
      if ((idea.value || "").trim().length < 4) { idea.focus(); return; }
      run(btn, out, async () => {
        const aud = document.getElementById("an-audience");
        const level = document.querySelector("#ts-announce [name=level]:checked");
        const d = await post(box.dataset.aiAnnounce, {
          idea: idea.value,
          tone: box.querySelector("[name=ai_tone]").value,
          audience_label: aud && aud.selectedIndex >= 0 ? aud.options[aud.selectedIndex].text : "",
          level: level ? level.value : "info",
        });
        document.getElementById("an-title").value = d.title || "";
        document.getElementById("an-message").value = d.message || "";
        out.replaceChildren(sourceTag(d.source), el("p", "ts-ai-why", "Brouillon inséré dans le titre et le message ci-dessous : relisez-le et complétez les [à préciser] avant d’envoyer."));
        document.getElementById("an-message").focus();
      });
    });
  });

  // 3) Statistiques : synthèse de la classe
  document.querySelectorAll("[data-ai-stats]").forEach((box) => {
    const btn = box.querySelector("[data-ai-run]");
    const out = box.querySelector("[data-ai-out]");
    btn.addEventListener("click", () => run(btn, out, async () => {
      const d = await post(box.dataset.aiStats);
      out.replaceChildren(
        sourceTag(d.source),
        el("p", "ts-ai-summary", d.summary),
        el("h4", null, "Constats"), list(d.highlights),
        el("h4", null, "Recommandations pour cette semaine"), list(d.recommendations),
      );
    }));
  });
})();
