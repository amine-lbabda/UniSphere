(function () {
  const KEY = "unisphere-study-mode";
  const body = document.body;
  const supported =
    body.classList.contains("space-student") ||
    body.classList.contains("space-teacher") ||
    body.classList.contains("space-admin");
  if (!supported) return;

  function apply(on) {
    body.classList.toggle("theme-study", on);
    const btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.innerHTML = on
        ? "<span aria-hidden='true'>☀️</span> Mode clair"
        : "<span aria-hidden='true'>🌙</span> Mode étude";
    }
  }

  // Thème choisi dans Paramètres : clair, étude, ou automatique (sombre 19 h–7 h).
  // Le bouton « Mode étude » reste un raccourci (préférence locale prioritaire).
  if (new URLSearchParams(location.search).get("theme_saved") === "1") {
    localStorage.removeItem(KEY);
  }
  const pref = body.dataset.themePref || "light";
  const hour = new Date().getHours();
  const fromPref = pref === "study" || (pref === "auto" && (hour >= 19 || hour < 7));
  const override = localStorage.getItem(KEY);
  apply(override === null ? fromPref : override === "1");

  document.getElementById("theme-toggle")?.addEventListener("click", () => {
    const next = !body.classList.contains("theme-study");
    localStorage.setItem(KEY, next ? "1" : "0");
    apply(next);
  });
})();
