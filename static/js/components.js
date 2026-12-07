/* Shared component behaviour for the Vanpere shell.
 *
 * Progressive enhancement only: every page is rendered complete by Django.
 * This file adds theme switching, table sorting/filtering/pagination, column
 * visibility, tabs, dialogs, toasts, dropdowns and upload previews. It never
 * fetches HTML and never writes markup from user input: new nodes are built
 * with createElement and textContent so a value cannot become script.
 */
(function () {
  "use strict";

  var root = document.documentElement;

  function read(key) {
    try { return window.localStorage.getItem(key); } catch (error) { return null; }
  }

  function write(key, value) {
    try { window.localStorage.setItem(key, value); } catch (error) { /* optional */ }
  }

  /* ------------------------------------------------------------------
     Theme: follows the system until the person chooses light or dark.
     prepaint.js has already applied the saved choice before first paint.
     ------------------------------------------------------------------ */
  function setUpTheme() {
    var buttons = Array.prototype.slice.call(
      document.querySelectorAll("[data-theme-toggle]")
    );
    if (!buttons.length) return;
    var storageKey = root.getAttribute("data-theme-storage") || "edusphere.app.theme";
    var media = window.matchMedia
      ? window.matchMedia("(prefers-color-scheme: dark)")
      : null;

    function isDark() {
      var theme = root.getAttribute("data-theme") || "system";
      if (theme === "dark") return true;
      if (theme === "light") return false;
      return Boolean(media && media.matches);
    }

    function apply(theme) {
      root.setAttribute("data-theme", theme);
      var dark = theme === "dark" || (theme === "system" && isDark());
      root.classList.toggle("dark", dark);
      root.style.colorScheme = dark ? "dark" : "light";
      buttons.forEach(function (button) {
        button.setAttribute("aria-pressed", dark ? "true" : "false");
        button.setAttribute(
          "aria-label",
          dark ? "Switch to light theme" : "Switch to dark theme"
        );
        button.setAttribute(
          "title",
          dark ? "Switch to light theme" : "Switch to dark theme"
        );
      });
    }

    apply(root.getAttribute("data-theme") || "system");

    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        var next = isDark() ? "light" : "dark";
        write(storageKey, next);
        apply(next);
      });
    });

    if (media && media.addEventListener) {
      media.addEventListener("change", function () {
        if (!read(storageKey)) apply("system");
      });
    }
  }

  /* ------------------------------------------------------------------
     Data tables
     ------------------------------------------------------------------ */
  function numberValue(text) {
    var cleaned = String(text || "").replace(/[^0-9.-]/g, "");
    if (!cleaned || cleaned === "-" || cleaned === ".") return null;
    var value = Number(cleaned);
    return Number.isFinite(value) ? value : null;
  }

  function setUpTable(container) {
    var table = container.querySelector("[data-table]");
    if (!table) return;
    var tbody = table.tBodies[0];
    if (!tbody) return;
    var allRows = Array.prototype.slice.call(tbody.rows).filter(function (row) {
      return !row.classList.contains("data-table-placeholder");
    });
    if (!allRows.length) {
      container.classList.add("is-empty");
      return;
    }
    var pageSize = parseInt(container.getAttribute("data-page-size"), 10) || 10;
    var search = container.querySelector("[data-table-search]");
    var filter = container.querySelector("[data-table-filter]");
    var pagination = container.querySelector("[data-table-pagination]");
    var emptyNote = container.querySelector(".data-table-empty");
    var headers = Array.prototype.slice.call(table.tHead ? table.tHead.rows[0].cells : []);
    var state = { page: 1, query: "", filter: "", sort: -1, direction: 1 };

    function cellText(row, index) {
      var cell = row.cells[index];
      return cell ? (cell.textContent || "").replace(/\s+/g, " ").trim() : "";
    }

    function visibleRows() {
      var query = state.query.toLowerCase();
      return allRows.filter(function (row) {
        var text = (row.textContent || "").replace(/\s+/g, " ").toLowerCase();
        if (query && text.indexOf(query) === -1) return false;
        if (state.filter && text.indexOf(state.filter.toLowerCase()) === -1) return false;
        return true;
      });
    }

    function draw() {
      var rows = visibleRows();
      if (state.sort >= 0) {
        rows = rows.slice().sort(function (a, b) {
          var left = cellText(a, state.sort);
          var right = cellText(b, state.sort);
          var aNum = numberValue(left);
          var bNum = numberValue(right);
          var result = (aNum !== null && bNum !== null)
            ? aNum - bNum
            : left.localeCompare(right, undefined, { numeric: true, sensitivity: "base" });
          return result * state.direction;
        });
      }

      var pages = Math.max(1, Math.ceil(rows.length / pageSize));
      if (state.page > pages) state.page = pages;
      var start = (state.page - 1) * pageSize;
      var shown = rows.slice(start, start + pageSize);

      allRows.forEach(function (row) { row.hidden = true; });
      shown.forEach(function (row) { row.hidden = false; });

      if (emptyNote) {
        emptyNote.hidden = rows.length !== 0;
        container.classList.toggle("is-empty", rows.length === 0);
      }
      drawPagination(pages);
      headers.forEach(function (header, index) {
        var active = index === state.sort;
        header.setAttribute(
          "aria-sort",
          active ? (state.direction === 1 ? "ascending" : "descending") : "none"
        );
        header.setAttribute("data-sort", active ? (state.direction === 1 ? "asc" : "desc") : "");
        header.tabIndex = 0;
        header.setAttribute("role", "columnheader");
      });
    }

    function drawPagination(pages) {
      if (!pagination) return;
      pagination.textContent = "";
      if (pages <= 1) return;

      function button(label, page, options) {
        var node = document.createElement("button");
        node.type = "button";
        node.textContent = label;
        if (options && options.current) node.setAttribute("aria-current", "page");
        if (options && options.disabled) node.disabled = true;
        if (options && options.label) node.setAttribute("aria-label", options.label);
        node.addEventListener("click", function () {
          state.page = page;
          draw();
        });
        pagination.appendChild(node);
      }

      button("Previous", Math.max(1, state.page - 1), {
        disabled: state.page === 1, label: "Previous page"
      });
      for (var page = 1; page <= pages; page += 1) {
        if (page === 1 || page === pages || Math.abs(page - state.page) <= 1) {
          button(String(page), page, {
            current: page === state.page, label: "Page " + page
          });
        } else if (Math.abs(page - state.page) === 2) {
          var gap = document.createElement("span");
          gap.className = "muted";
          gap.setAttribute("aria-hidden", "true");
          gap.textContent = "...";
          pagination.appendChild(gap);
        }
      }
      button("Next", Math.min(pages, state.page + 1), {
        disabled: state.page === pages, label: "Next page"
      });
    }

    headers.forEach(function (header, index) {
      function toggle(event) {
        if (event.type === "keydown" && event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        if (state.sort === index) {
          state.direction = state.direction === 1 ? -1 : 1;
        } else {
          state.sort = index;
          state.direction = 1;
        }
        state.page = 1;
        draw();
      }
      header.addEventListener("click", toggle);
      header.addEventListener("keydown", toggle);
    });

    if (search) {
      search.addEventListener("input", function () {
        state.query = search.value.trim();
        state.page = 1;
        draw();
      });
    }
    if (filter) {
      filter.addEventListener("change", function () {
        state.filter = filter.value;
        state.page = 1;
        draw();
      });
    }

    Array.prototype.slice.call(container.querySelectorAll("[data-column-toggle]")).forEach(
      function (box) {
        box.addEventListener("change", function () {
          var index = parseInt(box.getAttribute("data-column-toggle"), 10);
          if (!Number.isFinite(index)) return;
          var hidden = !box.checked;
          if (table.tHead && table.tHead.rows[0].cells[index]) {
            table.tHead.rows[0].cells[index].hidden = hidden;
          }
          allRows.forEach(function (row) {
            if (row.cells[index]) row.cells[index].hidden = hidden;
          });
        });
      }
    );

    draw();
  }

  /* ------------------------------------------------------------------
     Tabs
     ------------------------------------------------------------------ */
  function setUpTabs(tabs) {
    var buttons = Array.prototype.slice.call(tabs.querySelectorAll('[role="tab"]'));
    if (!buttons.length) return;

    function activate(index, focus) {
      buttons.forEach(function (button, position) {
        var selected = position === index;
        button.setAttribute("aria-selected", selected ? "true" : "false");
        button.tabIndex = selected ? 0 : -1;
        var panel = document.getElementById(button.getAttribute("aria-controls"));
        if (panel) panel.hidden = !selected;
      });
      if (focus) buttons[index].focus();
    }

    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        activate(buttons.indexOf(button), false);
      });
      button.addEventListener("keydown", function (event) {
        var index = buttons.indexOf(button);
        var next = null;
        if (event.key === "ArrowRight") next = (index + 1) % buttons.length;
        else if (event.key === "ArrowLeft") next = (index - 1 + buttons.length) % buttons.length;
        else if (event.key === "Home") next = 0;
        else if (event.key === "End") next = buttons.length - 1;
        if (next === null) return;
        event.preventDefault();
        activate(next, true);
      });
    });
  }

  /* ------------------------------------------------------------------
     Dialogs and confirmations
     ------------------------------------------------------------------ */
  function openDialog(dialog) {
    if (!dialog) return;
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
    }
    var focusable = dialog.querySelector(
      "input:not([type=hidden]), select, textarea, button, a[href]"
    );
    if (focusable) focusable.focus();
  }

  function closeDialog(dialog) {
    if (!dialog) return;
    if (typeof dialog.close === "function" && dialog.open) dialog.close();
    else dialog.removeAttribute("open");
  }

  function setUpDialogs() {
    Array.prototype.slice.call(document.querySelectorAll("[data-modal-open]")).forEach(
      function (trigger) {
        trigger.addEventListener("click", function (event) {
          event.preventDefault();
          openDialog(document.getElementById(trigger.getAttribute("data-modal-open")));
        });
      }
    );
    Array.prototype.slice.call(document.querySelectorAll("dialog.modal")).forEach(
      function (dialog) {
        Array.prototype.slice.call(dialog.querySelectorAll("[data-modal-close]")).forEach(
          function (button) {
            button.addEventListener("click", function () { closeDialog(dialog); });
          }
        );
        dialog.addEventListener("click", function (event) {
          if (event.target === dialog) closeDialog(dialog);
        });
        var form = dialog.querySelector("form[data-confirm-submit]");
        if (form) {
          form.addEventListener("submit", function (event) {
            var text = form.getAttribute("data-confirm-submit");
            if (text && !window.confirm(text)) event.preventDefault();
          });
        }
      }
    );
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      Array.prototype.slice.call(document.querySelectorAll("dialog.modal[open]")).forEach(
        closeDialog
      );
    });
  }

  /* ------------------------------------------------------------------
     Dropdowns (<details>) close after navigating or clicking elsewhere.
     ------------------------------------------------------------------ */
  function setUpDropdowns() {
    var menus = Array.prototype.slice.call(document.querySelectorAll("details.dropdown"));
    if (!menus.length) return;

    function closeOthers(current) {
      menus.forEach(function (menu) {
        if (menu !== current) menu.removeAttribute("open");
      });
    }

    menus.forEach(function (menu) {
      menu.addEventListener("toggle", function () {
        if (menu.open) closeOthers(menu);
      });
      Array.prototype.slice.call(menu.querySelectorAll("a, button")).forEach(function (item) {
        item.addEventListener("click", function () {
          if (item.tagName === "A") menu.removeAttribute("open");
        });
      });
    });

    document.addEventListener("click", function (event) {
      menus.forEach(function (menu) {
        if (menu.open && !menu.contains(event.target)) menu.removeAttribute("open");
      });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        menus.forEach(function (menu) { menu.removeAttribute("open"); });
      }
    });
  }

  /* ------------------------------------------------------------------
     Chart table fallbacks
     ------------------------------------------------------------------ */
  function setUpChartTables() {
    Array.prototype.slice.call(
      document.querySelectorAll("[data-chart-table-toggle]")
    ).forEach(function (button) {
      button.addEventListener("click", function () {
        var panel = document.getElementById(button.getAttribute("aria-controls"));
        if (!panel) return;
        var expanded = button.getAttribute("aria-expanded") === "true";
        button.setAttribute("aria-expanded", expanded ? "false" : "true");
        panel.hidden = expanded;
      });
    });
  }

  /* ------------------------------------------------------------------
     Upload preview: file names only, never a local object URL.
     ------------------------------------------------------------------ */
  function setUpUploaders() {
    Array.prototype.slice.call(document.querySelectorAll(".uploader")).forEach(
      function (uploader) {
        var input = uploader.querySelector('input[type="file"]');
        var output = uploader.querySelector("[data-upload-preview]");
        if (!input || !output) return;
        input.addEventListener("change", function () {
          output.textContent = "";
          if (!input.files || !input.files.length) return;
          var names = Array.prototype.map.call(input.files, function (file) {
            return file.name;
          });
          output.textContent = names.join(", ");
        });
      }
    );
  }

  /* ------------------------------------------------------------------
     Toasts: close buttons and timed dismissal.
     ------------------------------------------------------------------ */
  function closeToast(toast) {
    toast.classList.add("leaving");
    window.setTimeout(function () { toast.remove(); }, 200);
  }

  function setUpToasts() {
    var region = document.querySelector(".toast-region");
    if (!region) return;
    Array.prototype.slice.call(region.querySelectorAll(".toast")).forEach(function (toast) {
      var close = toast.querySelector("[data-toast-close]");
      if (close) close.addEventListener("click", function () { closeToast(toast); });
      if (!toast.hasAttribute("data-toast-persist")) {
        window.setTimeout(function () { closeToast(toast); }, 6000);
      }
    });
  }

  window.VanpereToast = function (message, kind) {
    var region = document.querySelector(".toast-region");
    if (!region) {
      region = document.createElement("div");
      region.className = "toast-region";
      region.setAttribute("role", "status");
      region.setAttribute("aria-live", "polite");
      document.body.appendChild(region);
    }
    var toast = document.createElement("div");
    toast.className = "toast " + (kind || "info");
    toast.textContent = message;
    var close = document.createElement("button");
    close.type = "button";
    close.className = "toast-close";
    close.setAttribute("aria-label", "Dismiss");
    close.setAttribute("data-toast-close", "");
    close.textContent = "×";
    close.addEventListener("click", function () { closeToast(toast); });
    toast.appendChild(close);
    region.appendChild(toast);
    window.setTimeout(function () { closeToast(toast); }, 6000);
  };

  /* ------------------------------------------------------------------
     Calendar: only real navigation links change the month.
     ------------------------------------------------------------------ */
  function setUpCalendars() {
    Array.prototype.slice.call(document.querySelectorAll("[data-calendar]")).forEach(
      function (calendar) {
        calendar.addEventListener("keydown", function (event) {
          var day = event.target.closest && event.target.closest(".day");
          if (!day) return;
          if (event.key === "Enter" || event.key === " ") day.click();
        });
      }
    );
  }

  /* ------------------------------------------------------------------
     Images: a missing upload must never leave an empty frame. A broken
     picture is hidden and its designed fallback (typically initials) is
     revealed. Static artwork is checked by the asset tests; this covers a
     database path whose file was not uploaded to production storage.
     ------------------------------------------------------------------ */
  function revealImageFallback(image) {
    image.hidden = true;
    var holder = image.closest("[data-image-fallback]");
    if (holder) holder.classList.add("image-missing");
  }

  function setUpImageFallbacks() {
    document.addEventListener(
      "error",
      function (event) {
        var image = event.target;
        if (!image || image.tagName !== "IMG") return;
        if (!image.hasAttribute("data-image-fallback")) return;
        revealImageFallback(image);
      },
      true
    );
    Array.prototype.slice
      .call(document.querySelectorAll("img[data-image-fallback]"))
      .forEach(function (image) {
        if (image.complete && image.naturalWidth === 0) revealImageFallback(image);
      });
  }

  function boot() {
    setUpTheme();
    setUpImageFallbacks();
    setUpDialogs();
    setUpDropdowns();
    setUpToasts();
    setUpUploaders();
    setUpCalendars();
    setUpChartTables();
    Array.prototype.slice.call(document.querySelectorAll("[data-data-table]")).forEach(
      setUpTable
    );
    Array.prototype.slice.call(document.querySelectorAll(".tabs")).forEach(setUpTabs);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
