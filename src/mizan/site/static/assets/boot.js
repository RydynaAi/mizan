// Applies the saved theme and language before the page paints.
(function () {
  var t = localStorage.getItem("mizan.theme");
  if (!t) t = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.dataset.theme = t;
  var l = localStorage.getItem("mizan.lang") || ((navigator.language || "").startsWith("ar") ? "ar" : "en");
  document.documentElement.lang = l;
  document.documentElement.dir = l === "ar" ? "rtl" : "ltr";
})();
