// Back office: on phones start with the menu collapsed so the page content comes first.
(function () {
  var d = document.querySelector("details[data-collapse-mobile]");
  if (d && window.matchMedia("(max-width: 820px)").matches) {
    d.open = false;
  }
})();
// Print buttons (CSP forbids inline handlers).
document.addEventListener("click", function (e) {
  var t = e.target.closest && e.target.closest("[data-print]");
  if (t) { e.preventDefault(); window.print(); }
});
if ("serviceWorker" in navigator) { window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () {}); }); }
