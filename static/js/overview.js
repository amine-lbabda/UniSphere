/* Vue d'ensemble : compteurs animés (≤ 300 ms) et bande repliable (mémorisée par espace). */
(function () {
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  document.querySelectorAll("[data-ov]").forEach(function (band) {
    if (band.dataset.ovReady) return;
    band.dataset.ovReady = "1";
    var key = "us-overview-collapsed-" + (band.dataset.ovSpace || "");
    var btn = band.querySelector("[data-ov-toggle]");
    var label = band.querySelector("[data-ov-toggle-label]");

    function setCollapsed(on) {
      band.classList.toggle("is-collapsed", on);
      if (btn) btn.setAttribute("aria-expanded", on ? "false" : "true");
      if (label) label.textContent = on ? "Afficher" : "Réduire";
    }
    try { setCollapsed(localStorage.getItem(key) === "1"); } catch (e) { /* stockage indisponible */ }
    if (btn) {
      btn.addEventListener("click", function () {
        var on = !band.classList.contains("is-collapsed");
        setCollapsed(on);
        try { localStorage.setItem(key, on ? "1" : "0"); } catch (e) { /* ignoré */ }
        if (!on) count(band);
      });
    }
    if (!band.classList.contains("is-collapsed")) count(band);
  });

  function count(band) {
    band.querySelectorAll("[data-ov-count]").forEach(function (el) {
      var target = parseInt(el.dataset.ovCount, 10);
      if (reduce || !target || target < 0) { el.textContent = String(target); return; }
      var start = null, duration = 300;
      function step(t) {
        if (start === null) start = t;
        var p = Math.min(1, (t - start) / duration);
        el.textContent = String(Math.round(target * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(step);
      }
      el.textContent = "0";
      requestAnimationFrame(step);
    });
  }
})();
