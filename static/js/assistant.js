/* Assistant UniSphere — guide l'utilisateur dans la plateforme. */
(function () {
  const root = document.getElementById("ua-root");
  if (!root) return;

  const fab = root.querySelector(".ua-fab");
  const panel = root.querySelector(".ua-panel");
  const body = root.querySelector(".ua-body");
  const form = root.querySelector(".ua-form");
  const input = form.querySelector("input");
  const url = root.dataset.url;
  const onboardingUrl = root.dataset.onboardingUrl;
  const tipsEl = document.getElementById("ua-tips");
  const tips = tipsEl ? JSON.parse(tipsEl.textContent) : [];
  const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "";

  function bubble(text, who, links, suggestions) {
    const el = document.createElement("div");
    el.className = "ua-msg " + who;
    el.textContent = text;
    (links || []).forEach((l) => {
      const a = document.createElement("a");
      a.href = l.url;
      a.className = "ua-link";
      a.textContent = "→ " + l.label;
      el.appendChild(document.createElement("br"));
      el.appendChild(a);
    });
    body.appendChild(el);
    if (suggestions && suggestions.length) chips(suggestions);
    body.scrollTop = body.scrollHeight;
  }

  function chips(list) {
    const wrap = document.createElement("div");
    wrap.className = "ua-chips";
    list.forEach((t) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "ua-chip";
      b.textContent = t;
      b.addEventListener("click", () => ask(t));
      wrap.appendChild(b);
    });
    body.appendChild(wrap);
  }

  async function ask(q) {
    bubble(q, "me");
    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify({ q }),
      });
      const data = await res.json();
      bubble(data.answer, "bot", data.links, data.suggestions);
    } catch (e) {
      bubble("Désolé, l’assistant est momentanément indisponible.", "bot");
    }
  }

  function open() {
    panel.classList.add("open");
    if (!body.childElementCount) {
      bubble("Bonjour 👋 Je suis le Guide UniSphere : je vous aide à trouver votre chemin dans la plateforme. Que voulez-vous faire ?", "bot", [], tips);
    }
    input.focus();
  }

  fab.addEventListener("click", () => {
    panel.classList.contains("open") ? panel.classList.remove("open") : open();
  });
  root.querySelector(".ua-close").addEventListener("click", () => panel.classList.remove("open"));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    ask(q);
  });

  // ─── Dictée vocale : parler au lieu d'écrire (reconnaissance vocale du navigateur) ───
  const mic = form.querySelector(".ua-mic");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (mic && Recognition) {
    mic.hidden = false;
    const placeholder = input.placeholder;
    let rec = null;
    let finalText = "";

    function stopListening() {
      mic.classList.remove("listening");
      mic.setAttribute("aria-pressed", "false");
      input.placeholder = placeholder;
    }

    mic.addEventListener("click", () => {
      if (rec) { rec.stop(); return; } // 2e clic : arrête et envoie
      if (window.speechSynthesis) window.speechSynthesis.cancel(); // coupe la lecture vocale
      rec = new Recognition();
      rec.lang = "fr-FR";
      rec.interimResults = true; // affiche les mots pendant qu'on parle
      rec.continuous = false;    // s'arrête tout seul après une pause
      finalText = "";
      input.value = "";

      rec.onstart = () => {
        mic.classList.add("listening");
        mic.setAttribute("aria-pressed", "true");
        input.placeholder = "🎙️ Je vous écoute… parlez maintenant";
      };
      rec.onresult = (e) => {
        let interim = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const txt = e.results[i][0].transcript;
          if (e.results[i].isFinal) finalText += txt; else interim += txt;
        }
        input.value = (finalText + interim).trim();
      };
      rec.onerror = (e) => {
        const msg = {
          "not-allowed": "Micro refusé : autorisez l’accès au micro dans le navigateur (icône 🔒 à gauche de l’adresse).",
          "service-not-allowed": "Micro refusé : autorisez l’accès au micro dans le navigateur.",
          "no-speech": "Je n’ai rien entendu. Réessayez en parlant plus près du micro.",
          "audio-capture": "Aucun micro détecté sur cet appareil.",
          "network": "La dictée vocale a besoin d’une connexion Internet.",
        }[e.error];
        if (msg) bubble(msg, "bot");
      };
      rec.onend = () => {
        stopListening();
        rec = null;
        const q = input.value.trim();
        if (q) { input.value = ""; ask(q); } // envoie automatiquement la question dictée
      };
      try { rec.start(); } catch (err) { rec = null; stopListening(); }
    });
  }

  // Première visite : ouverture automatique du guide, une seule fois.
  if (root.dataset.onboarding === "1") {
    setTimeout(open, 800);
    fetch(onboardingUrl, { method: "POST", headers: { "X-CSRFToken": csrf } });
  }
})();
