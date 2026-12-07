/* Résumés IA : bascule chapitre / fichier, glisser-déposer, voile pendant la génération. */
(function () {
  var form = document.querySelector("[data-ais-form]");
  if (!form) return;
  var panes = form.querySelectorAll("[data-ais-pane]");
  var drop = form.querySelector("[data-ais-drop]");
  var file = form.querySelector("[data-ais-file]");
  var name = form.querySelector("[data-ais-file-name]");
  var veil = document.querySelector("[data-ais-veil]");

  function sync() {
    var checked = form.querySelector("[data-ais-source]:checked");
    var src = checked ? checked.value : "file";
    panes.forEach(function (p) { p.hidden = p.dataset.aisPane !== src; });
  }
  form.querySelectorAll("[data-ais-source]").forEach(function (r) { r.addEventListener("change", sync); });
  sync();

  function showName() {
    var f = file.files && file.files[0];
    drop.classList.toggle("has-file", !!f);
    name.textContent = f ? f.name + " · " + Math.max(1, Math.round(f.size / 1024)) + " Ko" : "Glissez votre PDF ici ou cliquez pour choisir";
  }
  file.addEventListener("change", showName);
  ["dragenter", "dragover"].forEach(function (ev) { drop.addEventListener(ev, function () { drop.classList.add("is-drag"); }); });
  ["dragleave", "drop"].forEach(function (ev) { drop.addEventListener(ev, function () { drop.classList.remove("is-drag"); }); });

  form.addEventListener("submit", function (e) {
    var src = form.querySelector("[data-ais-source]:checked");
    if (src && src.value === "file" && !(file.files && file.files.length)) {
      e.preventDefault();
      file.click();
      return;
    }
    if (veil) veil.hidden = false;
    var btn = form.querySelector("[data-ais-go]");
    if (btn) btn.disabled = true;
  });
  window.addEventListener("pageshow", function () {
    if (veil) veil.hidden = true;
    var btn = form.querySelector("[data-ais-go]");
    if (btn) btn.disabled = false;
  });
})();
