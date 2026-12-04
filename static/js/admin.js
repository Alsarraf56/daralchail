// Back office: on phones start with the menu collapsed so the page content comes first.
(function () {
  var d = document.querySelector("details[data-collapse-mobile]");
  if (d && window.matchMedia("(max-width: 820px)").matches) {
    d.open = false;
  }
})();
