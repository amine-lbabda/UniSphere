/* UniSphere — page Paramètres : aperçu en direct de l'apparence, onglets, disponibilités. */
(function () {
  const body = document.body;

  // ─── Aperçu en direct (sans enregistrer) ───
  const form = document.getElementById("st-appearance");
  const preview = document.getElementById("st-preview");
  if (form) {
    const refresh = () => {
      const accent = form.querySelector("input[name=accent]:checked");
      if (accent) {
        body.dataset.accent = accent.value;
        const color = accent.closest(".st-swatch").dataset.color;
        preview?.style.setProperty("--pv", color);
      }
      const size = form.querySelector("input[name=text_size]:checked");
      if (size) body.dataset.text = size.value;
      const theme = form.querySelector("input[name=theme]:checked")?.value;
      if (theme) {
        const h = new Date().getHours();
        const dark = theme === "study" || (theme === "auto" && (h >= 19 || h < 7));
        body.classList.toggle("theme-study", dark);
      }
      const motion = form.querySelector("input[name=reduce_motion]");
      if (motion?.checked) body.dataset.motion = "reduce"; else delete body.dataset.motion;
    };
    form.addEventListener("change", refresh);
    refresh();
  }

  // ─── Onglet actif selon la section visible ───
  const tabs = [...document.querySelectorAll(".st-tabs a[href^='#']")];
  const sections = tabs.map((a) => document.querySelector(a.getAttribute("href"))).filter(Boolean);
  if ("IntersectionObserver" in window && sections.length) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => {
        if (!e.isIntersecting) return;
        tabs.forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#" + e.target.id));
      });
    }, { rootMargin: "-30% 0px -60% 0px" });
    sections.forEach((s) => io.observe(s));
  }

  // ─── Compteur de disponibilités ───
  const count = document.getElementById("st-avail-count");
  const cells = document.querySelectorAll(".st-avail input[name=slots]");
  const update = () => {
    const n = [...cells].filter((c) => c.checked).length;
    if (count) count.textContent = n
      ? `${n} créneau${n > 1 ? "x" : ""} sélectionné${n > 1 ? "s" : ""} · environ ${n * 3} h disponibles par semaine`
      : "Aucun créneau sélectionné : le matching ne tiendra pas compte de vos horaires.";
  };
  cells.forEach((c) => c.addEventListener("change", update));
  update();

  // ─── Accessibilité : aperçu en direct ───
  const demo = document.getElementById("st-a11y-demo");
  const dys = document.querySelector("input[name=dyslexia_font]");
  const hc = document.querySelector("input[name=high_contrast]");
  const a11y = () => {
    demo?.classList.toggle("dys", !!dys?.checked);
    demo?.classList.toggle("hc", !!hc?.checked);
  };
  dys?.addEventListener("change", a11y);
  hc?.addEventListener("change", a11y);
  a11y();

  document.getElementById("st-tts-test")?.addEventListener("click", () => {
    if (!window.speechSynthesis) return alert("Votre navigateur ne prend pas en charge la lecture vocale.");
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(demo.querySelector("p").textContent);
    u.lang = "fr-FR";
    const v = speechSynthesis.getVoices().find((x) => x.lang && x.lang.startsWith("fr"));
    if (v) u.voice = v;
    speechSynthesis.speak(u);
  });

})();

// ─── Aperçu de la signature (Paramètres → Enseignement) ───
(function () {
  const input = document.getElementById("st-signature");
  const box = document.querySelector("[name=sign_with_office_hours]");
  const text = document.getElementById("st-sign-text");
  const hours = document.getElementById("st-sign-hours");
  if (!input || !text) return;
  const sync = () => {
    text.textContent = input.value.trim() ? "\n" + input.value.trim() : "";
    text.style.whiteSpace = "pre-line";
    if (hours && box) hours.hidden = !box.checked;
  };
  input.addEventListener("input", sync);
  box?.addEventListener("change", sync);
  sync();
})();
