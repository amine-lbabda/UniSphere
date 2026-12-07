/* Quiz par l'IA : pendant la génération (quelques secondes), un voile indique
   ce qui se passe réellement — aucune progression simulée. */
(() => {
  "use strict";
  const forms = document.querySelectorAll("[data-aiq]");
  if (!forms.length) return;

  let veil = null;
  function showVeil(form) {
    if (!veil) {
      veil = document.createElement("div");
      veil.className = "aiq-veil";
      veil.setAttribute("role", "status");
      veil.setAttribute("aria-live", "polite");
      veil.innerHTML = '<div class="aiq-card"><span class="aiq-orb" aria-hidden="true"><i></i><i></i><i></i></span><p class="aiq-title"></p><p class="aiq-sub"></p></div>';
      document.body.append(veil);
    }
    const n = form.querySelector("[name=n_questions]")?.value || "5";
    const ai = form.dataset.aiqAi === "1";
    veil.querySelector(".aiq-title").textContent = ai
      ? `L’IA rédige ${n} questions…`
      : `Préparation de ${n} questions…`;
    veil.querySelector(".aiq-sub").textContent = ai
      ? `À partir du contenu du chapitre « ${form.dataset.aiqChapter} ». Le quiz sera créé en brouillon pour relecture.`
      : `Aucun modèle d’IA n’est configuré : les questions sont tirées du texte des ressources du chapitre « ${form.dataset.aiqChapter} ».`;
    veil.hidden = false;
    requestAnimationFrame(() => veil.classList.add("is-on"));
  }

  forms.forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (form.dataset.busy) { e.preventDefault(); return; }
      form.dataset.busy = "1";
      form.querySelector(".aiq-btn")?.setAttribute("aria-disabled", "true");
      showVeil(form);
    });
  });
  // Retour arrière depuis la page du quiz : on retire le voile
  window.addEventListener("pageshow", (e) => {
    if (!e.persisted) return;
    forms.forEach((f) => { delete f.dataset.busy; f.querySelector(".aiq-btn")?.removeAttribute("aria-disabled"); });
    if (veil) { veil.classList.remove("is-on"); veil.hidden = true; }
  });
})();
