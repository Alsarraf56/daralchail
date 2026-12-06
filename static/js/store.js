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
// favourites: toggle without a page reload (the form still works without JavaScript)
(function () {
  document.querySelectorAll("form[data-fav]").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (!window.fetch) return;
      e.preventDefault();
      var b = f.querySelector(".fav-btn");
      fetch(f.action, {method: "POST", body: new FormData(f), headers: {"Accept": "application/json"}, credentials: "same-origin"})
        .then(function (r) { if (!r.ok) throw r; return r.json(); })
        .then(function (d) {
          var name = (b.getAttribute("aria-label") || "").split(": ").slice(1).join(": ");
          b.setAttribute("aria-pressed", d.on ? "true" : "false");
          b.setAttribute("aria-label", d.label + (name ? ": " + name : ""));
          b.title = d.label;
          var t = b.querySelector(".fav-text"); if (t) t.textContent = d.label;
          document.querySelectorAll("[data-fav-count]").forEach(function (c) { c.textContent = d.count; });
          b.disabled = false;
        })
        .catch(function () { f.submit(); });
    });
  });
})();
// polish: header shadow + back-to-top on scroll, toast auto-hide, sticky buy bar once the main button scrolls away
(function () {
  var header = document.querySelector(".site-header"), top = document.querySelector("[data-to-top]");
  var buyBar = document.querySelector("[data-buy-bar]"), mainBuy = document.querySelector(".unit-form button[type=submit]");
  function onScroll() {
    var y = window.scrollY || 0;
    if (header) header.classList.toggle("scrolled", y > 8);
    if (top) top.hidden = y < 900;
    if (buyBar && mainBuy) buyBar.hidden = mainBuy.getBoundingClientRect().bottom > 0;
  }
  window.addEventListener("scroll", onScroll, {passive: true});
  onScroll();
  if (top) top.addEventListener("click", function (e) {
    e.preventDefault();
    var smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({top: 0, behavior: smooth ? "smooth" : "auto"});
    var m = document.getElementById("main"); if (m) m.focus({preventScroll: true});
  });
  var toast = document.querySelector("[data-toast]");
  if (toast) {
    var hide = function () { toast.classList.add("hide"); setTimeout(function () { toast.remove(); }, 350); };
    var t = setTimeout(hide, 6000);
    toast.addEventListener("mouseenter", function () { clearTimeout(t); });
    toast.addEventListener("focusin", function () { clearTimeout(t); });
    toast.querySelector("[data-toast-close]").addEventListener("click", hide);
  }
})();
// quantity steppers: product page buttons change the field; cart field saves itself after typing
(function () {
  document.querySelectorAll("[data-stepper]").forEach(function (s) {
    var input = s.querySelector("input");
    s.querySelectorAll("[data-step]").forEach(function (b) {
      b.addEventListener("click", function () {
        var min = +input.min || 1, max = +input.max || 999;
        input.value = Math.min(max, Math.max(min, (parseInt(input.value, 10) || min) + (+b.dataset.step)));
        input.dispatchEvent(new Event("change", {bubbles: true}));
      });
    });
  });
  document.querySelectorAll("input[data-autosubmit]").forEach(function (i) {
    var t;
    i.addEventListener("change", function () { clearTimeout(t); t = setTimeout(function () { i.form.requestSubmit ? i.form.requestSubmit() : i.form.submit(); }, 400); });
  });
})();
// top strip: tap the code to copy it exactly as written
(function () {
  document.querySelectorAll("[data-copy]").forEach(function (b) {
    b.addEventListener("click", function () {
      var done = function () {
        var s = b.querySelector(".promo-copied"); if (!s) return;
        s.textContent = document.documentElement.lang === "ar" ? " ✓ تم النسخ" : " ✓ Copied";
        setTimeout(function () { s.textContent = ""; }, 2000);
      };
      if (navigator.clipboard) navigator.clipboard.writeText(b.dataset.copy).then(done, function () {});
    });
  });
})();
// soft reveal of cards/tiles as they scroll into view (skipped when the user prefers reduced motion)
(function () {
  if (!("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var els = document.querySelectorAll("main .card, main .cat-tile, main section > h2");
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
  }, {rootMargin: "0px 0px -40px 0px"});
  els.forEach(function (el, i) {
    if (el.getBoundingClientRect().top < window.innerHeight) return;  // already visible: no flash
    el.classList.add("reveal"); el.style.transitionDelay = (i % 4) * 60 + "ms"; io.observe(el);
  });
})();
