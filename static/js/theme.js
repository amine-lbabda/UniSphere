/* Mode nuit (classe theme-study sur <body>), mémorisé dans le navigateur. */
(function () {
  const KEY = "unisphere-study-mode";
  const body = document.body;
  if (!/\bspace-(student|teacher|admin)\b/.test(body.className)) return;
  const btn = document.getElementById("theme-toggle");

  function apply(on) {
    body.classList.toggle("theme-study", on);
    if (!btn) return;
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    const label = on ? "Mode clair" : "Mode nuit";
    btn.title = label;
    const sr = btn.querySelector(".us-sr");
    if (sr) sr.textContent = label;
  }

  // Thème choisi dans Paramètres : clair, nuit, ou automatique (sombre 19 h–7 h).
  // Le bouton de la barre du haut reste un raccourci (préférence locale prioritaire).
  let override = null;
  try {
    if (new URLSearchParams(location.search).get("theme_saved") === "1") localStorage.removeItem(KEY);
    override = localStorage.getItem(KEY);
  } catch (_) { /* stockage indisponible */ }
  const pref = body.dataset.themePref || "light";
  const hour = new Date().getHours();
  const fromPref = pref === "study" || (pref === "auto" && (hour >= 19 || hour < 7));
  apply(override === null ? fromPref : override === "1");

  btn?.addEventListener("click", () => {
    const next = !body.classList.contains("theme-study");
    try { localStorage.setItem(KEY, next ? "1" : "0"); } catch (_) { /* ignore */ }
    apply(next);
  });
})();
