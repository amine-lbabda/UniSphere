/* Carte mentale interactive (SVG, sans bibliothèque) : branches réparties à gauche
   et à droite, repliables (clic / Entrée), zoom à la molette, déplacement à la souris,
   recentrage et export en image PNG. */
(function () {
  var host = document.querySelector("[data-aimm]");
  var dataEl = document.getElementById("aimm-data");
  if (!host || !dataEl) return;
  var stage = host.querySelector("[data-aimm-stage]");
  var tree = JSON.parse(dataEl.textContent || "{}");
  var NS = "http://www.w3.org/2000/svg";
  var PALETTE = ["#6d5dfc", "#ec4899", "#0d9488", "#f59e0b", "#0ea5e9", "#8b5cf6", "#ef4444", "#22c55e"];
  var FONT = '600 13px "Inter", system-ui, sans-serif';
  var ctx = document.createElement("canvas").getContext("2d");
  var GAP_X = 46, GAP_Y = 12, NODE_H = 34, MAX_W = 220;

  // Préparation : ids, couleurs, côtés, état replié
  var uid = 0;
  function prep(node, depth, color) {
    node.id = ++uid;
    node.depth = depth;
    node.color = color;
    node.children = (node.children || []).filter(function (c) { return c && c.label; });
    node.collapsed = false;
    node.children.forEach(function (c, i) { prep(c, depth + 1, depth === 0 ? PALETTE[i % PALETTE.length] : color); });
  }
  prep(tree, 0, "#0f172a");
  tree.children.forEach(function (c, i) { c.side = i % 2 === 0 ? 1 : -1; });

  function lines(label, depth) {
    ctx.font = depth === 0 ? '700 16px "Fraunces", Georgia, serif' : FONT;
    var words = String(label).split(/\s+/), out = [], cur = "";
    words.forEach(function (w) {
      var t = cur ? cur + " " + w : w;
      if (ctx.measureText(t).width > MAX_W && cur) { out.push(cur); cur = w; } else cur = t;
    });
    if (cur) out.push(cur);
    return out.slice(0, 3);
  }
  function size(node) {
    node.lines = lines(node.label, node.depth);
    ctx.font = node.depth === 0 ? '700 16px "Fraunces", Georgia, serif' : FONT;
    var w = Math.max.apply(null, node.lines.map(function (l) { return ctx.measureText(l).width; }));
    node.w = Math.ceil(w) + (node.depth === 0 ? 40 : 26);
    node.h = (node.depth === 0 ? 44 : NODE_H) + (node.lines.length - 1) * 16;
  }
  function visibleKids(n) { return n.collapsed ? [] : n.children; }
  function span(n) {
    size(n);
    var kids = visibleKids(n);
    if (!kids.length) { n.span = n.h; return n.span; }
    var total = kids.reduce(function (s, c) { return s + span(c); }, 0) + GAP_Y * (kids.length - 1);
    n.span = Math.max(n.h, total);
    return n.span;
  }
  function place(n, x, y, dir) {
    n.x = x; n.y = y;
    var kids = visibleKids(n);
    if (!kids.length) return;
    var total = kids.reduce(function (s, c) { return s + c.span; }, 0) + GAP_Y * (kids.length - 1);
    var cy = y - total / 2;
    kids.forEach(function (c) {
      var cx = x + dir * (n.w / 2 + GAP_X + c.w / 2);
      place(c, cx, cy + c.span / 2, dir);
      cy += c.span + GAP_Y;
    });
  }

  var svg = document.createElementNS(NS, "svg");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Carte mentale : " + tree.label);
  var view = document.createElementNS(NS, "g");
  svg.appendChild(view);
  stage.appendChild(svg);
  var tx = 0, ty = 0, k = 1;
  function apply() { view.setAttribute("transform", "translate(" + tx + "," + ty + ") scale(" + k + ")"); }

  function el(name, attrs, parent) {
    var e = document.createElementNS(NS, name);
    for (var a in attrs) e.setAttribute(a, attrs[a]);
    if (parent) parent.appendChild(e);
    return e;
  }

  function render() {
    while (view.firstChild) view.removeChild(view.firstChild);
    size(tree);
    var sides = { "1": [], "-1": [] };
    if (!tree.collapsed) tree.children.forEach(function (c) { sides[c.side].push(c); });
    tree.x = 0; tree.y = 0;
    [1, -1].forEach(function (dir) {
      var kids = sides[dir];
      kids.forEach(span);
      var total = kids.reduce(function (s, c) { return s + c.span; }, 0) + GAP_Y * Math.max(0, kids.length - 1);
      var cy = -total / 2;
      kids.forEach(function (c) {
        place(c, dir * (tree.w / 2 + GAP_X * 1.4 + c.w / 2), cy + c.span / 2, dir);
        cy += c.span + GAP_Y;
      });
    });
    var links = el("g", {}, view), nodes = el("g", {}, view);
    (function draw(n, dir) {
      visibleKids(n).forEach(function (c) {
        var d = n.depth === 0 ? c.side : dir;
        var x1 = n.x + d * n.w / 2, x2 = c.x - d * c.w / 2, mx = (x1 + x2) / 2;
        el("path", { d: "M" + x1 + "," + n.y + " C" + mx + "," + n.y + " " + mx + "," + c.y + " " + x2 + "," + c.y, class: "aimm-link", stroke: c.color }, links);
        draw(c, d);
      });
      var g = el("g", { class: "aimm-node", transform: "translate(" + (n.x - n.w / 2) + "," + (n.y - n.h / 2) + ")" }, nodes);
      var fill = n.depth === 0 ? "#1e1b4b" : n.depth === 1 ? n.color : "#ffffff";
      var text = n.depth <= 1 ? "#ffffff" : "#0f172a";
      el("rect", { width: n.w, height: n.h, rx: n.depth === 0 ? 16 : 11, fill: fill, stroke: n.depth >= 2 ? n.color : "none", "stroke-width": n.depth >= 2 ? 1.6 : 0 }, g);
      n.lines.forEach(function (l, i) {
        var t = el("text", {
          x: n.w / 2, y: n.h / 2 + (i - (n.lines.length - 1) / 2) * 16 + 5, "text-anchor": "middle", fill: text,
          "font-family": n.depth === 0 ? "Fraunces, Georgia, serif" : "Inter, system-ui, sans-serif",
          "font-size": n.depth === 0 ? 16 : 13, "font-weight": n.depth === 0 ? 700 : 600
        }, g);
        t.textContent = l;
      });
      if (n.children.length) {
        g.setAttribute("tabindex", "0");
        g.setAttribute("role", "button");
        g.setAttribute("aria-expanded", n.collapsed ? "false" : "true");
        g.setAttribute("aria-label", n.label + (n.collapsed ? " (replié, " + n.children.length + " éléments)" : ""));
        if (n.collapsed) {
          var bx = n.depth === 0 ? n.w : (dir === -1 ? -10 : n.w + 10);
          el("circle", { cx: bx, cy: n.h / 2, r: 10, fill: n.depth === 0 ? "#6d5dfc" : n.color }, g);
          var c = el("text", { x: bx, y: n.h / 2 + 4, "text-anchor": "middle", fill: "#fff", "font-size": 11, "font-weight": 700, "font-family": "Inter, system-ui, sans-serif" }, g);
          c.textContent = n.children.length;
        }
        var toggle = function () { n.collapsed = !n.collapsed; render(); };
        g.addEventListener("click", function (e) { if (!moved) toggle(); e.stopPropagation(); });
        g.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
      }
    })(tree, 1);
  }

  function fit() {
    var box = view.getBBox(), W = stage.clientWidth, H = stage.clientHeight;
    if (!box.width) return;
    k = Math.min(1.4, Math.max(0.25, Math.min((W - 40) / box.width, (H - 40) / box.height)));
    tx = W / 2 - (box.x + box.width / 2) * k;
    ty = H / 2 - (box.y + box.height / 2) * k;
    apply();
  }

  // Zoom et déplacement
  stage.addEventListener("wheel", function (e) {
    e.preventDefault();
    var r = stage.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
    var nk = Math.min(3, Math.max(0.2, k * (e.deltaY < 0 ? 1.12 : 1 / 1.12)));
    tx = px - (px - tx) * (nk / k); ty = py - (py - ty) * (nk / k); k = nk;
    apply();
  }, { passive: false });
  var drag = null, moved = false;
  stage.addEventListener("pointerdown", function (e) { drag = { x: e.clientX, y: e.clientY, tx: tx, ty: ty }; moved = false; });
  window.addEventListener("pointermove", function (e) {
    if (!drag) return;
    var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) moved = true;
    tx = drag.tx + dx; ty = drag.ty + dy; apply();
  });
  window.addEventListener("pointerup", function () { drag = null; setTimeout(function () { moved = false; }, 0); });
  stage.addEventListener("keydown", function (e) {
    var step = 40;
    if (e.target !== stage) return;
    if (e.key === "+" || e.key === "=") k = Math.min(3, k * 1.15);
    else if (e.key === "-") k = Math.max(0.2, k / 1.15);
    else if (e.key === "ArrowLeft") tx += step;
    else if (e.key === "ArrowRight") tx -= step;
    else if (e.key === "ArrowUp") ty += step;
    else if (e.key === "ArrowDown") ty -= step;
    else return;
    e.preventDefault(); apply();
  });

  host.querySelector("[data-aimm-fit]").addEventListener("click", fit);
  host.querySelector("[data-aimm-expand]").addEventListener("click", function () {
    (function open(n) { n.collapsed = false; n.children.forEach(open); })(tree);
    render(); fit();
  });
  host.querySelector("[data-aimm-png]").addEventListener("click", function () {
    var box = view.getBBox(), pad = 30, scale = 2;
    var clone = svg.cloneNode(true);
    clone.setAttribute("xmlns", NS);
    clone.setAttribute("width", box.width + pad * 2);
    clone.setAttribute("height", box.height + pad * 2);
    clone.setAttribute("viewBox", (box.x - pad) + " " + (box.y - pad) + " " + (box.width + pad * 2) + " " + (box.height + pad * 2));
    clone.firstChild.removeAttribute("transform");
    clone.querySelectorAll(".aimm-link").forEach(function (p) { p.setAttribute("fill", "none"); p.setAttribute("stroke-width", "2.2"); p.setAttribute("opacity", "0.75"); });
    var url = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(clone));
    var img = new Image();
    img.onload = function () {
      var c = document.createElement("canvas");
      c.width = (box.width + pad * 2) * scale; c.height = (box.height + pad * 2) * scale;
      var g = c.getContext("2d");
      g.fillStyle = "#ffffff"; g.fillRect(0, 0, c.width, c.height);
      g.drawImage(img, 0, 0, c.width, c.height);
      var a = document.createElement("a");
      a.download = (tree.label || "carte-mentale").replace(/[^\w\-À-ÿ ]+/g, "").trim() + ".png";
      a.href = c.toDataURL("image/png");
      a.click();
    };
    img.src = url;
  });

  render();
  // Au départ : branches de 2ᵉ niveau repliées si la carte est très chargée
  var leaves = tree.children.reduce(function (s, c) { return s + c.children.length; }, 0);
  if (leaves > 28) { tree.children.forEach(function (c) { if (c.children.length) c.collapsed = true; }); render(); }
  requestAnimationFrame(fit);
  window.addEventListener("resize", fit);
})();
