/* Coquille UniSphere : tiroir mobile, repli du sidebar sur ordinateur. */
(function () {
  const root = document.documentElement;
  const body = document.body;
  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.querySelector("[data-us-backdrop]");
  const menuBtn = document.querySelector("[data-us-menu]");
  const closeBtn = document.querySelector("[data-us-close]");
  const collapseBtn = document.querySelector("[data-us-collapse]");
  const mobile = window.matchMedia("(max-width: 960px)");
  const KEY = "unisphere.sidebar";
  if (!sidebar) return;

  // ── Tiroir (mobile / tablette) ──
  let lastFocus = null;
  function setDrawer(open) {
    body.classList.toggle("us-drawer-open", open);
    if (backdrop) backdrop.hidden = !open;
    menuBtn?.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) {
      lastFocus = document.activeElement;
      (sidebar.querySelector(".us-nav-link.is-active") || sidebar.querySelector("a, button"))?.focus();
    } else if (lastFocus) {
      lastFocus.focus();
      lastFocus = null;
    }
  }
  menuBtn?.addEventListener("click", () => setDrawer(!body.classList.contains("us-drawer-open")));
  closeBtn?.addEventListener("click", () => setDrawer(false));
  backdrop?.addEventListener("click", () => setDrawer(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && body.classList.contains("us-drawer-open")) setDrawer(false);
  });
  mobile.addEventListener?.("change", (e) => {
    if (!e.matches) setDrawer(false);
    syncCollapsed();
  });

  // ── Repli (ordinateur) ──
  function stored() {
    try { return localStorage.getItem(KEY) === "collapsed"; } catch (_) { return false; }
  }
  function syncCollapsed() {
    const collapsed = !mobile.matches && root.classList.contains("us-collapsed");
    collapseBtn?.setAttribute("aria-expanded", collapsed ? "false" : "true");
    const label = collapsed ? "Agrandir le menu" : "Réduire le menu";
    collapseBtn?.setAttribute("aria-label", label);
    if (collapseBtn) collapseBtn.title = label;
  }
  collapseBtn?.addEventListener("click", () => {
    const next = !root.classList.contains("us-collapsed");
    root.classList.toggle("us-collapsed", next);
    try { localStorage.setItem(KEY, next ? "collapsed" : "open"); } catch (_) { /* ignore */ }
    syncCollapsed();
  });
  if (!mobile.matches && stored()) root.classList.add("us-collapsed");
  syncCollapsed();
})();
