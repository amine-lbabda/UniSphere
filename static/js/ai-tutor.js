/* Tuteur IA : envoi sans rechargement, captures collées (Ctrl+V), glisser-déposer,
   formules KaTeX, copie des réponses. Sans JavaScript, le formulaire fonctionne quand même. */
(function () {
  var root = document.querySelector("[data-ait]");
  if (!root) return;
  var form = root.querySelector("[data-ait-form]");
  var thread = root.querySelector("[data-ait-thread]");
  var input = root.querySelector("[data-ait-input]");
  var fileInput = root.querySelector("[data-ait-file]");
  var drop = root.querySelector("[data-ait-drop]");
  var chip = root.querySelector("[data-ait-chip]");
  var chipImg = root.querySelector("[data-ait-chip-img]");
  var chipIco = root.querySelector("[data-ait-chip-ico]");
  var chipName = root.querySelector("[data-ait-chip-name]");
  var send = root.querySelector("[data-ait-send]");
  var quota = root.querySelector("[data-ait-quota]");
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var busy = false;

  function math(el) {
    if (window.renderMathInElement) {
      window.renderMathInElement(el, {
        delimiters: [
          { left: "$$", right: "$$", display: true },
          { left: "$", right: "$", display: false },
          { left: "\\(", right: "\\)", display: false },
          { left: "\\[", right: "\\]", display: true }
        ],
        throwOnError: false
      });
    }
  }
  function toBottom() { thread.scrollTo({ top: thread.scrollHeight, behavior: reduce ? "auto" : "smooth" }); }
  function autosize() { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 220) + "px"; }

  window.addEventListener("load", function () { math(thread); thread.scrollTop = thread.scrollHeight; });

  input.addEventListener("input", autosize);
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (typeof form.requestSubmit === "function") form.requestSubmit(); else form.submit();
    }
  });

  root.querySelectorAll("[data-ait-example]").forEach(function (b) {
    b.addEventListener("click", function () {
      input.value = b.dataset.aitExample;
      var mode = b.dataset.aitMode || "explain";
      var radio = form.querySelector('input[name="mode"][value="' + mode + '"]');
      if (radio) radio.checked = true;
      autosize();
      input.focus();
    });
  });

  // ─── Pièce jointe : bouton, collage, glisser-déposer ───
  function showChip(file) {
    if (!file) { chip.hidden = true; return; }
    chipName.textContent = file.name;
    var isImg = /^image\//.test(file.type);
    chipImg.hidden = !isImg;
    chipIco.hidden = isImg;
    if (isImg) chipImg.src = URL.createObjectURL(file);
    chip.hidden = false;
  }
  function setFile(file) {
    try {
      var dt = new DataTransfer();
      dt.items.add(file);
      fileInput.files = dt.files;
    } catch (e) { return; }
    showChip(file);
  }
  fileInput.addEventListener("change", function () { showChip(fileInput.files[0]); });
  root.querySelector("[data-ait-chip-clear]").addEventListener("click", function () {
    fileInput.value = "";
    showChip(null);
    input.focus();
  });
  input.addEventListener("paste", function (e) {
    var items = (e.clipboardData && e.clipboardData.items) || [];
    for (var i = 0; i < items.length; i++) {
      if (items[i].kind === "file") {
        var f = items[i].getAsFile();
        if (f) {
          e.preventDefault();
          var ext = (f.type.split("/")[1] || "png").replace("jpeg", "jpg");
          var named = new File([f], f.name && f.name !== "image." + ext ? f.name : "capture." + ext, { type: f.type });
          setFile(named);
        }
        return;
      }
    }
  });
  ["dragenter", "dragover"].forEach(function (ev) {
    drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("is-drag"); });
  });
  ["dragleave", "drop"].forEach(function (ev) {
    drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("is-drag"); });
  });
  drop.addEventListener("drop", function (e) {
    var f = e.dataTransfer && e.dataTransfer.files[0];
    if (f) setFile(f);
  });

  // ─── Copier une réponse ───
  thread.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-ait-copy]");
    if (!btn) return;
    var md = btn.closest(".ait-bubble").querySelector(".ait-md");
    navigator.clipboard && navigator.clipboard.writeText(md.innerText).then(function () {
      btn.textContent = "Copié ✓";
      setTimeout(function () { btn.textContent = "Copier"; }, 1600);
    });
  });

  // ─── Envoi ───
  function typing() {
    var el = document.createElement("article");
    el.className = "ait-msg ait-msg--assistant ait-typing";
    el.innerHTML = '<span class="ait-avatar ai3d-orb is-mini is-busy" aria-hidden="true"><span class="ai3d-core"></span><i></i><i></i></span><div class="ait-bubble"><i></i><i></i><i></i><span>Le tuteur réfléchit…</span></div>';
    return el;
  }
  function errorBox(msg) {
    var el = document.createElement("p");
    el.className = "ait-banner";
    el.setAttribute("role", "alert");
    el.textContent = msg;
    return el;
  }

  form.addEventListener("submit", function (e) {
    if (!window.fetch || !window.FormData) return; // envoi classique
    e.preventDefault();
    if (busy) return;
    if (!input.value.trim() && !(fileInput.files && fileInput.files.length)) { input.focus(); return; }
    busy = true;
    send.disabled = true;
    var data = new FormData(form);
    var welcome = thread.querySelector("[data-ait-welcome]");
    if (welcome) welcome.remove();
    var pending = typing();
    thread.appendChild(pending);
    toBottom();

    fetch(form.action, { method: "POST", body: data, headers: { "x-requested-with": "fetch", accept: "application/json" }, credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
      .then(function (res) {
        pending.remove();
        if (!res.ok) { thread.appendChild(errorBox(res.body.error || "Envoi impossible.")); toBottom(); return; }
        var wrap = document.createElement("div");
        wrap.innerHTML = res.body.html;
        var added = Array.prototype.slice.call(wrap.children);
        added.forEach(function (n) { thread.appendChild(n); math(n); });
        input.value = "";
        autosize();
        fileInput.value = "";
        showChip(null);
        if (quota && typeof res.body.quota_left === "number") {
          var n = res.body.quota_left;
          quota.textContent = n + " question" + (n > 1 ? "s" : "") + " restante" + (n > 1 ? "s" : "") + " cette heure";
        }
        if (!form.querySelector('input[name="conversation"]')) {
          var hidden = document.createElement("input");
          hidden.type = "hidden"; hidden.name = "conversation"; hidden.value = res.body.conversation;
          form.appendChild(hidden);
          var course = form.querySelector(".ait-course");
          var sub = root.querySelector(".ait-head p");
          if (sub) {
            var sel = course && course.querySelector("select");
            sub.textContent = sel && sel.value ? "Module " + sel.options[sel.selectedIndex].text : "Question libre";
          }
          if (course) course.hidden = true;
          if (history.pushState) history.pushState({}, "", res.body.url);
          var h2 = root.querySelector(".ait-head h2");
          if (h2) h2.textContent = res.body.title;
        }
        var last = added[added.length - 1];
        if (last) last.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
      })
      .catch(function () {
        pending.remove();
        thread.appendChild(errorBox("Connexion perdue : réessayez."));
      })
      .finally(function () { busy = false; send.disabled = false; input.focus(); });
  });
})();
