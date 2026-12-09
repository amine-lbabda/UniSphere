/* Calendrier d'équipe : ligne « maintenant » qui avance, filtres qui
   s'appliquent dès le choix, inclinaison légère des cartes d'équipe. */
(function () {
  "use strict";
  var root = document.querySelector(".cc");
  if (!root) return;
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    document.body.getAttribute("data-motion") === "reduce";

  // Filtres groupe / projet : appliqués dès la sélection
  root.querySelectorAll("select[data-autosubmit]").forEach(function (sel) {
    sel.addEventListener("change", function () { sel.form.submit(); });
  });

  // Ligne « maintenant » : avance chaque minute et reste visible au chargement
  var now = root.querySelector(".cc-now");
  if (now) {
    var startHour = parseInt(now.getAttribute("data-start-hour"), 10) || 0;
    var hourPx = parseInt(now.getAttribute("data-hour-px"), 10) || 64;
    var place = function () {
      var d = new Date();
      now.style.top = ((d.getHours() - startHour) * 60 + d.getMinutes()) * hourPx / 60 + "px";
    };
    place();
    setInterval(place, 60000);
  }

  // Cartes d'équipe : légère inclinaison 3D qui suit la souris
  if (!reduce) {
    root.querySelectorAll(".cc-team").forEach(function (card) {
      card.addEventListener("pointermove", function (ev) {
        var r = card.getBoundingClientRect();
        var x = (ev.clientX - r.left) / r.width - 0.5;
        var y = (ev.clientY - r.top) / r.height - 0.5;
        card.style.transform = "translateY(-4px) rotateX(" + (-y * 8).toFixed(2) + "deg) rotateY(" + (x * 10).toFixed(2) + "deg)";
      });
      card.addEventListener("pointerleave", function () { card.style.transform = ""; });
    });
  }
})();
