/* Applied in <head> before the first paint. External so the CSP never has to
 * allow inline scripts. Everything is optional and failure-safe: a blocked
 * localStorage simply leaves the server-rendered defaults in place. */
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.remove("no-js");

  try {
    var themeKey = root.getAttribute("data-theme-storage");
    if (themeKey) {
      var savedTheme = window.localStorage.getItem(themeKey);
      if (savedTheme === "dark" || savedTheme === "light") {
        root.setAttribute("data-theme", savedTheme);
      }
    }
  } catch (error) { /* storage may be disabled */ }

  try {
    var theme = root.getAttribute("data-theme") || "system";
    var prefersDark = window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches;
    var dark = theme === "dark" || (theme === "system" && prefersDark);
    root.classList.toggle("dark", dark);
    root.style.colorScheme = dark ? "dark" : "light";
  } catch (error) { /* the page still works with light colours */ }

  try {
    var navKey = root.getAttribute("data-nav-storage");
    if (navKey && window.localStorage.getItem(navKey) === "1") {
      root.classList.add("nav-collapsed");
    }
  } catch (error) { /* keep the expanded default */ }
})();
