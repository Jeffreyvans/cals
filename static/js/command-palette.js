/* Keyboard-first search and command palette for the signed-in shell.
 *
 * Progressive enhancement only. The server renders every page and every
 * navigation link; this file collects those links, adds a small set of shell
 * actions and filters them in a native <dialog>. It never fetches HTML and
 * never builds markup from user input: nodes use createElement/textContent so
 * a typed query cannot become script.
 */
(function () {
  "use strict";

  var dialog = document.getElementById("commandPalette");
  if (!dialog) return;

  var input = document.getElementById("commandPaletteInput");
  var results = document.getElementById("commandPaletteResults");
  var empty = document.getElementById("commandPaletteEmpty");
  var status = document.getElementById("commandPaletteStatus");
  var form = document.querySelector("[data-command-form]");
  var formInput = document.querySelector("[data-command-input]");
  var searchUrl = dialog.getAttribute("data-global-search-url") || "";
  var lastFocus = null;
  var suppressFocusOpen = false;
  var items = [];
  var visible = [];
  var active = -1;

  function clean(text) {
    return String(text || "").replace(/\s+/g, " ").trim();
  }

  function normalize(text) {
    var value = clean(text).toLowerCase();
    return value.normalize
      ? value.normalize("NFD").replace(/[\u0300-\u036f]/g, "")
      : value;
  }

  function iconFrom(element) {
    if (!element) return null;
    var icon = element.querySelector(".icon-glyph");
    return icon ? icon.cloneNode(true) : null;
  }

  function addItem(item) {
    var key = item.type + "|" + (item.href || item.action) + "|" + item.label;
    if (items.some(function (existing) { return existing.key === key; })) return;
    item.key = key;
    item.order = items.length;
    item.search = normalize(item.label + " " + item.group);
    items.push(item);
  }

  function collect() {
    items = [];

    document.querySelectorAll(".topbar-quick .dropdown-panel a").forEach(function (link) {
      addItem({
        type: "link",
        group: "Quick actions",
        label: clean(link.textContent),
        href: link.getAttribute("href"),
        icon: iconFrom(link),
      });
    });

    document.querySelectorAll(".side nav .nav-group").forEach(function (section) {
      var groupLabel = section.querySelector(".nav-group-toggle .nav-label-text");
      var group = clean(groupLabel ? groupLabel.textContent : "") || "Navigate";
      section.querySelectorAll(".nav-group-body a[href]").forEach(function (link) {
        var text = link.querySelector(".nav-text");
        var label = clean(text ? text.textContent : link.getAttribute("aria-label") || link.textContent);
        if (!label) return;
        addItem({
          type: "link",
          group: group,
          label: label,
          href: link.getAttribute("href"),
          icon: iconFrom(link),
        });
      });
    });

    var profile = document.querySelector(".topbar-profile");
    if (profile) {
      addItem({
        type: "link",
        group: "Account",
        label: "Profile and settings",
        href: profile.getAttribute("href"),
        icon: iconFrom(profile),
      });
    }

    var feedback = document.querySelector(".topbar-feedback");
    if (feedback) {
      addItem({
        type: "link",
        group: "Support",
        label: feedback.getAttribute("aria-label") || clean(feedback.textContent),
        href: feedback.getAttribute("href"),
        icon: iconFrom(feedback),
      });
    }

    var theme = document.querySelector("[data-theme-toggle]");
    if (theme) {
      addItem({
        type: "action",
        action: "theme",
        group: "Preferences",
        label: "Switch colour theme",
        icon: iconFrom(theme),
      });
    }
  }

  function searchItem(query) {
    if (!searchUrl || !query) return null;
    return {
      type: "search",
      group: "Search",
      label: 'Search all records for "' + query + '"',
      href: searchUrl + "?q=" + encodeURIComponent(query),
      icon: iconFrom(document.querySelector(".command-search-icon")),
      order: 10000,
      search: normalize(query),
    };
  }

  function rank(item, query) {
    if (!query) return 1;
    var label = normalize(item.label);
    if (label === query) return 0;
    if (label.indexOf(query) === 0) return 1;
    var words = label.split(/[^a-z0-9]+/);
    if (words.some(function (word) { return word.indexOf(query) === 0; })) return 2;
    if (label.indexOf(query) !== -1) return 3;
    if (item.search.indexOf(query) !== -1) return 4;
    var tokens = query.split(/\s+/).filter(Boolean);
    if (tokens.length > 1 && tokens.every(function (token) {
      return item.search.indexOf(token) !== -1;
    })) return 5;
    return -1;
  }

  function matches(query) {
    var found = items.map(function (item) {
      return { item: item, score: rank(item, query) };
    }).filter(function (entry) {
      return entry.score !== -1;
    });
    found.sort(function (a, b) {
      return a.score - b.score || a.item.order - b.item.order;
    });
    var list = found.map(function (entry) { return entry.item; });
    var extra = searchItem(clean(input.value));
    if (extra) list.push(extra);
    return list;
  }

  function setActive(index, scroll) {
    var nodes = results.querySelectorAll(".command-item");
    if (!nodes.length) {
      active = -1;
      input.setAttribute("aria-activedescendant", "");
      return;
    }
    if (index < 0) index = 0;
    if (index >= nodes.length) index = nodes.length - 1;
    nodes.forEach(function (node, position) {
      var selected = position === index;
      node.classList.toggle("is-active", selected);
      node.setAttribute("aria-selected", selected ? "true" : "false");
    });
    active = index;
    var current = nodes[index];
    input.setAttribute("aria-activedescendant", current.id);
    if (scroll && current.scrollIntoView) {
      current.scrollIntoView({ block: "nearest" });
    }
  }

  function activate(item) {
    if (!item) return;
    if (item.type === "action" && item.action === "theme") {
      var theme = document.querySelector("[data-theme-toggle]");
      if (theme) theme.click();
      closePalette();
      return;
    }
    if (item.href) {
      window.location.assign(item.href);
    }
  }

  function itemNode(item, index) {
    var node;
    if (item.type === "link" || item.type === "search") {
      node = document.createElement("a");
      node.href = item.href;
    } else {
      node = document.createElement("button");
      node.type = "button";
    }
    node.className = "command-item";
    node.id = "command-option-" + index;
    node.setAttribute("role", "option");
    node.setAttribute("aria-selected", "false");

    var icon = document.createElement("span");
    icon.className = "command-icon";
    icon.setAttribute("aria-hidden", "true");
    if (item.icon) icon.appendChild(item.icon);
    node.appendChild(icon);

    var label = document.createElement("span");
    label.className = "command-label";
    label.textContent = item.label;
    node.appendChild(label);

    var hint = document.createElement("span");
    hint.className = "command-hint";
    hint.textContent = item.type === "search" ? "Search" : item.group;
    node.appendChild(hint);

    node.addEventListener("mouseenter", function () { setActive(index, false); });
    node.addEventListener("focus", function () { setActive(index, false); });
    node.addEventListener("click", function (event) {
      if (item.type === "action") {
        event.preventDefault();
        activate(item);
      }
    });
    return node;
  }

  function render() {
    var query = clean(input.value);
    var list = matches(normalize(query));
    var fragment = document.createDocumentFragment();
    var groups = [];
    var byName = {};
    var ordered = [];

    list.forEach(function (item) {
      var group = byName[item.group];
      if (!group) {
        group = { name: item.group, items: [] };
        byName[item.group] = group;
        groups.push(group);
      }
      group.items.push(item);
    });

    groups.forEach(function (group) {
      var section = document.createElement("div");
      section.className = "command-group";
      section.setAttribute("role", "presentation");

      var heading = document.createElement("p");
      heading.className = "command-group-label";
      heading.textContent = group.name;
      section.appendChild(heading);

      group.items.forEach(function (item) {
        var index = ordered.length;
        ordered.push(item);
        section.appendChild(itemNode(item, index));
      });
      fragment.appendChild(section);
    });

    results.replaceChildren(fragment);
    /* The visible list follows DOM order, so arrow keys and Enter always
       refer to the same row even when results are grouped. */
    visible = ordered;
    var hasResults = visible.length > 0;
    empty.hidden = hasResults;
    results.hidden = !hasResults;
    setActive(hasResults ? 0 : -1, false);

    if (status) {
      if (!hasResults) {
        status.textContent = "No results";
      } else if (query) {
        status.textContent = visible.length + (visible.length === 1 ? " result" : " results");
      } else {
        status.textContent = visible.length + " pages and actions";
      }
    }
  }

  function openPalette(prefill) {
    if (dialog.open) return;
    var origin = document.activeElement;
    if (!origin || origin === document.body || origin === document.documentElement) {
      origin = document.querySelector("[data-command-open]") || formInput || origin;
    }
    lastFocus = origin;
    input.value = prefill || "";
    render();
    if (typeof dialog.showModal === "function") {
      dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
      dialog.classList.add("is-fallback");
    }
    document.body.classList.add("command-open");
    window.requestAnimationFrame(function () {
      input.focus();
      input.select();
    });
  }

  function closePalette(restore) {
    if (!dialog.open) return;
    if (typeof dialog.close === "function") {
      dialog.close();
    } else {
      dialog.removeAttribute("open");
    }
    document.body.classList.remove("command-open");
    input.setAttribute("aria-activedescendant", "");
    if (restore !== false && lastFocus && lastFocus.focus) {
      suppressFocusOpen = true;
      lastFocus.focus();
      window.setTimeout(function () { suppressFocusOpen = false; }, 0);
    }
    lastFocus = null;
  }

  function move(delta) {
    if (!visible.length) return;
    var next = active + delta;
    if (next < 0) next = visible.length - 1;
    if (next >= visible.length) next = 0;
    setActive(next, true);
  }

  function setUpTriggers() {
    document.querySelectorAll("[data-command-open]").forEach(function (button) {
      button.addEventListener("click", function () {
        openPalette(formInput ? formInput.value : "");
      });
    });

    if (form && formInput) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        openPalette(formInput.value);
      });
      formInput.addEventListener("click", function () {
        openPalette(formInput.value);
      });
      formInput.addEventListener("focusin", function () {
        if (!suppressFocusOpen) openPalette(formInput.value);
      });
    }

    document.addEventListener("keydown", function (event) {
      if (event.repeat) return;
      if ((event.metaKey || event.ctrlKey) && String(event.key).toLowerCase() === "k") {
        event.preventDefault();
        if (dialog.open) {
          closePalette();
        } else {
          openPalette("");
        }
      }
    });
  }

  function setUpDialog() {
    dialog.addEventListener("cancel", function (event) {
      event.preventDefault();
      closePalette();
    });
    dialog.addEventListener("close", function () {
      document.body.classList.remove("command-open");
      if (lastFocus && lastFocus.focus) {
        suppressFocusOpen = true;
        lastFocus.focus();
        window.setTimeout(function () { suppressFocusOpen = false; }, 0);
      }
      lastFocus = null;
    });
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) closePalette();
    });

    input.addEventListener("input", render);
    input.addEventListener("keydown", function (event) {
      if (event.isComposing) return;
      if (event.key === "Escape") {
        event.preventDefault();
        closePalette();
      } else if (event.key === "ArrowDown") {
        event.preventDefault();
        move(1);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        move(-1);
      } else if (event.key === "Home") {
        event.preventDefault();
        setActive(0, true);
      } else if (event.key === "End") {
        event.preventDefault();
        setActive(visible.length - 1, true);
      } else if (event.key === "Enter") {
        event.preventDefault();
        if (active >= 0 && visible[active]) {
          activate(visible[active]);
        } else if (searchUrl && clean(input.value)) {
          var query = clean(input.value);
          window.location.assign(searchUrl + "?q=" + encodeURIComponent(query));
        }
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    collect();
    setUpDialog();
    setUpTriggers();

    var mac = /Mac|iPhone|iPad|iPod/.test(navigator.platform || "");
    document.querySelectorAll("[data-command-kbd]").forEach(function (node) {
      node.textContent = mac ? "Cmd K" : "Ctrl K";
    });
  });
})();
