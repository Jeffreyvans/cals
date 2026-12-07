/* Accessible navigation shell: desktop rail, compact drawer, collapsible
 * headings and bottom tabs. No framework, no inline script, no HTML injection.
 * The server renders a complete, usable page; this file only enhances it. */
(function () {
  "use strict";

  var root = document.documentElement;
  var side = document.getElementById("side");
  var overlay = document.getElementById("sideOverlay");
  var drawerToggle = document.getElementById("menuToggle");
  var collapseToggle = document.getElementById("navCollapse");

  function read(key) {
    try { return window.localStorage.getItem(key); } catch (error) { return null; }
  }

  function write(key, value) {
    try { window.localStorage.setItem(key, value); } catch (error) { /* optional */ }
  }

  function compact() {
    return window.matchMedia && window.matchMedia("(max-width: 1024px)").matches;
  }

  function focusables() {
    if (!side) return [];
    return Array.prototype.slice.call(side.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
      'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )).filter(function (element) {
      return element.offsetParent !== null || element === document.activeElement;
    });
  }

  /* ---------- desktop rail ---------- */
  function setCollapsed(collapsed, persist) {
    root.classList.toggle("nav-collapsed", collapsed);
    if (collapseToggle) {
      collapseToggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
      collapseToggle.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
      collapseToggle.setAttribute("title", collapsed ? "Expand navigation ([)" : "Collapse navigation ([)");
    }
    if (persist) {
      var key = root.getAttribute("data-nav-storage");
      if (key) write(key, collapsed ? "1" : "0");
    }
    if (collapsed && side) setDrawer(false);
  }

  /* ---------- compact drawer ---------- */
  var lastFocus = null;

  function setDrawer(open) {
    if (!side) return;
    side.classList.toggle("open", open);
    if (overlay) overlay.classList.toggle("show", open);
    document.body.classList.toggle("nav-open", open);
    if (drawerToggle) {
      drawerToggle.setAttribute("aria-expanded", open ? "true" : "false");
      drawerToggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    }
    if (open) {
      lastFocus = document.activeElement;
      var first = focusables()[0];
      if (first) first.focus();
    } else if (lastFocus && lastFocus.focus && !side.contains(lastFocus)) {
      lastFocus.focus();
      lastFocus = null;
    }
  }

  /* ---------- collapsible nav headings ---------- */
  function setUpGroups() {
    var buttons = Array.prototype.slice.call(
      document.querySelectorAll("[data-nav-group-toggle]")
    );
    if (!buttons.length) return;
    var key = root.getAttribute("data-nav-groups-storage");
    var state = {};
    if (key) {
      try { state = JSON.parse(read(key) || "{}") || {}; } catch (error) { state = {}; }
    }
    buttons.forEach(function (button) {
      var section = button.closest(".nav-group");
      var body = document.getElementById(button.getAttribute("aria-controls"));
      if (!section || !body) return;
      var name = section.getAttribute("data-nav-group") || "";
      var collapsed = state[name] === false;

      function apply(next) {
        section.classList.toggle("collapsed", next);
        body.hidden = next;
        button.setAttribute("aria-expanded", next ? "false" : "true");
        state[name] = !next;
        if (key) write(key, JSON.stringify(state));
      }

      apply(collapsed);
      button.addEventListener("click", function () {
        apply(!section.classList.contains("collapsed"));
      });
    });
  }

  /* ---------- top-bar dropdowns ---------- */
  function setUpDropdowns() {
    var dropdowns = Array.prototype.slice.call(
      document.querySelectorAll("details.dropdown")
    );
    if (!dropdowns.length) return;

    dropdowns.forEach(function (details) {
      var summary = details.querySelector("summary");
      if (!summary) return;
      summary.setAttribute("aria-haspopup", "menu");
      summary.setAttribute("aria-expanded", details.open ? "true" : "false");
      details.addEventListener("toggle", function () {
        summary.setAttribute("aria-expanded", details.open ? "true" : "false");
        if (!details.open) return;
        dropdowns.forEach(function (other) {
          if (other !== details) other.open = false;
        });
      });
      details.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && details.open) {
          event.preventDefault();
          details.open = false;
          summary.focus();
        }
      });
    });

    document.addEventListener("pointerdown", function (event) {
      dropdowns.forEach(function (details) {
        if (details.open && !details.contains(event.target)) details.open = false;
      });
    });
  }

  /* ---------- current page: shape, weight and text, not colour alone ---------- */
  function markActive(selector) {
    var container = document.querySelector(selector);
    if (!container) return;
    var links = Array.prototype.slice.call(container.querySelectorAll("a[href]"));
    var here = window.location.pathname.replace(/\/+$/, "") || "/";
    var best = null;
    var bestLength = -1;
    links.forEach(function (link) {
      var path;
      try {
        path = new URL(link.href, window.location.origin).pathname.replace(/\/+$/, "") || "/";
      } catch (error) { return; }
      var matches = path === "/" ? here === "/" : here === path || here.indexOf(path + "/") === 0;
      if (matches && path.length > bestLength) {
        best = link;
        bestLength = path.length;
      }
    });
    if (best) {
      best.classList.add("active");
      best.setAttribute("aria-current", "page");
    }
  }

  function labelNavLinks() {
    if (!side) return;
    Array.prototype.slice.call(side.querySelectorAll("nav a")).forEach(function (link) {
      var text = link.querySelector(".nav-text");
      if (!text) return;
      var label = (text.textContent || "").trim();
      if (label) {
        if (!link.getAttribute("aria-label")) link.setAttribute("aria-label", label);
        if (!link.getAttribute("title")) link.setAttribute("title", label);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    setCollapsed(root.classList.contains("nav-collapsed"), false);
    labelNavLinks();
    setUpGroups();
    setUpDropdowns();
    markActive(".side nav");
    markActive(".mobile-tabs");

    if (collapseToggle) {
      collapseToggle.addEventListener("click", function () {
        setCollapsed(!root.classList.contains("nav-collapsed"), true);
      });
    }
    if (drawerToggle) {
      drawerToggle.addEventListener("click", function () {
        setDrawer(!side.classList.contains("open"));
      });
    }
    if (overlay) overlay.addEventListener("click", function () { setDrawer(false); });

    document.addEventListener("pointerdown", function (event) {
      if (!side || !side.classList.contains("open")) return;
      if (side.contains(event.target)) return;
      if (drawerToggle && drawerToggle.contains(event.target)) return;
      if (overlay && overlay.contains(event.target)) return;
      setDrawer(false);
    });

    document.addEventListener("keydown", function (event) {
      var open = side && side.classList.contains("open");
      if (event.key === "Escape" && open) {
        setDrawer(false);
        if (drawerToggle) drawerToggle.focus();
        return;
      }
      if (event.key === "Tab" && open) {
        var items = focusables();
        if (!items.length) return;
        var first = items[0];
        var last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
        return;
      }
      if (event.key === "[" && !compact() && !event.metaKey && !event.ctrlKey && !event.altKey) {
        var target = event.target;
        var tag = target && target.tagName ? target.tagName.toLowerCase() : "";
        if (["input", "textarea", "select"].indexOf(tag) !== -1 ||
            (target && target.isContentEditable)) return;
        event.preventDefault();
        setCollapsed(!root.classList.contains("nav-collapsed"), true);
      }
    });

    if (side) {
      Array.prototype.slice.call(side.querySelectorAll("nav a")).forEach(function (link) {
        link.addEventListener("click", function () {
          if (compact()) setDrawer(false);
        });
      });

      var startX = null;
      var startY = null;
      side.addEventListener("touchstart", function (event) {
        var touch = event.touches && event.touches[0];
        if (!touch) return;
        startX = touch.clientX;
        startY = touch.clientY;
      }, { passive: true });
      side.addEventListener("touchend", function (event) {
        if (startX === null || startY === null) return;
        var touch = event.changedTouches && event.changedTouches[0];
        if (touch) {
          var dx = touch.clientX - startX;
          var dy = touch.clientY - startY;
          if (dx > 60 && Math.abs(dy) < dx / 2) setDrawer(false);
        }
        startX = null;
        startY = null;
      }, { passive: true });
    }

    window.addEventListener("resize", function () {
      if (side && side.classList.contains("open")) setDrawer(false);
    });
  });
})();
