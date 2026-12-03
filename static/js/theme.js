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

  let initial = false;
  try { initial = localStorage.getItem(KEY) === "1"; } catch (_) { /* stockage indisponible */ }
  apply(initial);

  btn?.addEventListener("click", () => {
    const next = !body.classList.contains("theme-study");
    try { localStorage.setItem(KEY, next ? "1" : "0"); } catch (_) { /* ignore */ }
    apply(next);
  });
})();
