// Progressive enhancement only: every feature works without JavaScript.
(function () {
  var input = document.querySelector("input[data-autocomplete]");
  if (input) {
    var list = document.getElementById("ac-list"), timer = null, lang = document.documentElement.lang, idx = -1;
    function close() { list.hidden = true; input.setAttribute("aria-expanded", "false"); idx = -1; }
    input.addEventListener("input", function () {
      clearTimeout(timer);
      var q = input.value.trim();
      if (q.length < 2) { close(); return; }
      timer = setTimeout(function () {
        fetch(input.dataset.autocomplete + "?q=" + encodeURIComponent(q), {headers: {"Accept": "application/json"}})
          .then(function (r) { return r.ok ? r.json() : {results: []}; })
          .then(function (d) {
            list.textContent = "";
            (d.results || []).forEach(function (p, i) {
              var li = document.createElement("li"), a = document.createElement("a");
              li.setAttribute("role", "option"); li.id = "ac-" + i;
              a.href = "/" + lang + "/p/" + encodeURIComponent(p.slug) + "/";
              a.textContent = lang === "ar" ? p.name_ar : p.name_en;   // textContent: no HTML injection
              li.appendChild(a); list.appendChild(li);
            });
            list.hidden = !d.results || !d.results.length;
            input.setAttribute("aria-expanded", list.hidden ? "false" : "true");
          }).catch(close);
      }, 200);
    });
    input.addEventListener("keydown", function (e) {
      var items = list.querySelectorAll("a");
      if (list.hidden || !items.length) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        idx = (idx + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        items.forEach(function (a, i) { a.setAttribute("aria-selected", i === idx ? "true" : "false"); });
        input.setAttribute("aria-activedescendant", "ac-" + idx);
      } else if (e.key === "Enter" && idx >= 0) { e.preventDefault(); items[idx].click(); }
      else if (e.key === "Escape") { close(); }
    });
    document.addEventListener("click", function (e) { if (!list.contains(e.target) && e.target !== input) close(); });
  }
  var off = document.getElementById("offline");
  if (off) {
    window.addEventListener("offline", function () { off.hidden = false; });
    window.addEventListener("online", function () { off.hidden = true; });
  }
  var errs = document.getElementById("errs");
  if (errs) errs.focus();
  // prevent double submit of checkout / payment forms (server is idempotent anyway)
  document.querySelectorAll("form").forEach(function (f) {
    f.addEventListener("submit", function () {
      var b = f.querySelector("button[type=submit],button:not([type])");
      if (b && f.method.toLowerCase() === "post" && !b.name) setTimeout(function () { b.disabled = true; }, 0);
    });
  });
  // 3D hero stage follows the pointer (skipped when the user prefers reduced motion)
  var stage = document.querySelector("[data-tilt]");
  if (stage && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    var host = stage.closest(".hero-row") || stage;
    host.addEventListener("pointermove", function (e) {
      var r = host.getBoundingClientRect();
      var x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
      stage.style.setProperty("--ry", (x * 16).toFixed(2) + "deg");
      stage.style.setProperty("--rx", (-y * 10).toFixed(2) + "deg");
    });
    host.addEventListener("pointerleave", function () {
      stage.style.setProperty("--ry", "0deg"); stage.style.setProperty("--rx", "0deg");
    });
  }
})();

// ---- installable app (PWA) ----
(function () {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () {}); });
  }
  var btn = document.querySelector("[data-install]");
  var standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
  var deferred = null;
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault(); deferred = e; if (btn && !standalone) btn.hidden = false;
  });
  if (btn) btn.addEventListener("click", function () {
    if (!deferred) return; deferred.prompt();
    deferred.userChoice.finally(function () { deferred = null; btn.hidden = true; });
  });
  window.addEventListener("appinstalled", function () { if (btn) btn.hidden = true; });
  var ios = /iphone|ipad|ipod/i.test(navigator.userAgent) && !window.MSStream;
  var hint = document.querySelector("[data-ios-hint]");
  if (ios && !standalone && hint) hint.hidden = false;
})();
