/* Editeur chapitres -> ressources : formulaire du module et page d'un chapitre. */
(function () {
  "use strict";
  /* Chapitres et ressources : tout se construit sans quitter le formulaire */
  const resBox = document.querySelector("[data-res-formset]");
  if (resBox) {
    const chaps = resBox.querySelector("[data-chaps]");
    const tpl = resBox.querySelector("[data-res-template]");
    const chapTpl = resBox.querySelector("[data-chap-template]");
    const total = resBox.querySelector('input[name="res-TOTAL_FORMS"]');
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const guess = (name) => {
      const ext = (name.split(".").pop() || "").toLowerCase();
      if (ext === "pdf") return "pdf";
      if (["mp4", "webm", "mov", "m4v", "ogg", "ogv"].includes(ext)) return "video";
      if (["ppt", "pptx", "odp", "key"].includes(ext)) return "presentation";
      return "document";
    };
    const renumber = () => {
      const items = resBox.querySelectorAll("[data-res-row]");
      items.forEach((row, i) => {
        row.querySelectorAll("[name^='res-'], [id^='id_res-'], label[for^='id_res-']").forEach((el) => {
          ["name", "id", "for"].forEach((a) => {
            const v = el.getAttribute(a);
            if (v) el.setAttribute(a, v.replace(/res-(\d+|__prefix__)-/, `res-${i}-`));
          });
        });
      });
      resBox.querySelectorAll("[data-chap]").forEach((chap) => {
        chap.querySelectorAll("[data-res-row]").forEach((row, i) => {
          const n = row.querySelector("[data-res-num]");
          if (n) n.textContent = i + 1;
        });
      });
      const offset = parseInt(chaps?.dataset.chapOffset || "0", 10) || 0;
      resBox.querySelectorAll("[data-chaps] [data-chap-num]").forEach((n, i) => { n.textContent = offset + i + 1; });
      total.value = items.length;
    };
    const pop = (el) => {
      if (reduce) return;
      el.classList.add("is-born");
      window.setTimeout(() => el.classList.remove("is-born"), 320);
    };
    // Lignes renvoyées après une erreur : chacune retourne dans son chapitre
    resBox.querySelectorAll("[data-res-row]").forEach((row) => {
      const key = row.querySelector("[data-res-chapter]")?.value || "";
      if (key === (row.closest("[data-chap]")?.dataset.chap || "")) return;
      const home = resBox.querySelector(`[data-chap="${CSS.escape(key)}"] [data-res-rows]`);
      if (home) home.append(row);
    });
    renumber();

    let nextKey = 1;
    resBox.querySelectorAll('input[name="chap_key"]').forEach((k) => {
      nextKey = Math.max(nextKey, parseInt(k.value.slice(1), 10) + 1 || 1);
    });
    resBox.querySelector("[data-chap-add]")?.addEventListener("click", () => {
      const key = `n${nextKey++}`;
      chaps.insertAdjacentHTML("beforeend", chapTpl.innerHTML.replaceAll("__key__", key));
      const chap = chaps.lastElementChild;
      renumber();
      pop(chap);
      chap.querySelector("[data-chap-title]").focus();
    });

    resBox.addEventListener("click", (e) => {
      const add = e.target.closest("[data-res-add]");
      if (add) {
        const chap = add.closest("[data-chap]");
        const rows = chap.querySelector("[data-res-rows]");
        rows.insertAdjacentHTML("beforeend", tpl.innerHTML);
        const row = rows.lastElementChild;
        const key = row.querySelector("[data-res-chapter]");
        if (key) key.value = chap.dataset.chap;
        renumber();
        pop(row);
        row.querySelector("input[type=text]")?.focus();
        return;
      }
      const rm = e.target.closest("[data-res-remove]");
      if (rm) {
        const chap = rm.closest("[data-chap]");
        rm.closest("[data-res-row]").remove();
        renumber();
        chap.querySelector("[data-res-add]").focus();
        return;
      }
      const rmChap = e.target.closest("[data-chap-remove]");
      if (rmChap) {
        const chap = rmChap.closest("[data-chap]");
        const n = chap.querySelectorAll("[data-res-row]").length;
        if (n && !window.confirm(`Retirer ce chapitre et ses ${n} ressource${n > 1 ? "s" : ""} non enregistrée${n > 1 ? "s" : ""} ?`)) return;
        chap.remove();
        renumber();
        resBox.querySelector("[data-chap-add]")?.focus();
      }
    });
    resBox.addEventListener("change", (e) => {
      const input = e.target.closest("[data-res-file]");
      if (!input || !input.files || !input.files[0]) return;
      const row = input.closest("[data-res-row]");
      const file = input.files[0];
      const title = row.querySelector("input[type=text]");
      if (title && !title.value) title.value = file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ");
      const type = row.querySelector("[data-res-type]");
      if (type) type.value = guess(file.name);
    });
  }

})();
