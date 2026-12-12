/* Progressive enhancement for the roles and individual-permission screens.
 *
 * Everything here is optional: without JavaScript the pages still work. The
 * matrix keeps its own horizontal scroll, the account table still submits the
 * ticked rows, and the permission editor still saves whatever is selected.
 * This file only makes those tasks quicker on a phone or with many rows.
 */
(function () {
  "use strict";

  var PHONE = 760;

  function text(value) {
    return String(value == null ? "" : value).toLowerCase().trim();
  }

  /* ------------------------------------------------------------------
     Permission matrix: on a phone show one role column at a time.
     ------------------------------------------------------------------ */
  function setUpMatrixRolePicker() {
    var picker = document.querySelector("[data-matrix-role]");
    if (!picker) return;

    var cells = Array.prototype.slice.call(
      document.querySelectorAll(".matrix [data-role]")
    );
    if (!cells.length) return;

    function apply() {
      var phone = window.innerWidth <= PHONE;
      var chosen = picker.value;
      cells.forEach(function (cell) {
        var hidden = phone && cell.getAttribute("data-role") !== chosen;
        cell.classList.toggle("matrix-col-hidden", hidden);
        if (hidden) {
          cell.setAttribute("aria-hidden", "true");
        } else {
          cell.removeAttribute("aria-hidden");
        }
      });
      picker.hidden = !phone;
    }

    picker.addEventListener("change", apply);
    window.addEventListener("resize", apply);
    apply();
  }

  /* ------------------------------------------------------------------
     Accounts tab: tick rows, count them, enable the bulk button.
     ------------------------------------------------------------------ */
  function setUpBulkSelection() {
    var form = document.getElementById("accountsBulkForm");
    if (!form) return;
    var all = form.querySelector("[data-select-all]");
    var boxes = Array.prototype.slice.call(
      form.querySelectorAll("[data-row-select]")
    );
    var button = form.querySelector("[data-bulk-apply]");
    var count = form.querySelector("[data-bulk-count]");
    if (!boxes.length) return;

    function selected() {
      return boxes.filter(function (box) { return box.checked; });
    }

    function update() {
      var chosen = selected();
      var n = chosen.length;
      if (button) button.disabled = n === 0;
      if (count) {
        count.textContent = n === 0
          ? "Select one or more accounts."
          : n + " account" + (n === 1 ? "" : "s") + " selected.";
      }
      if (all) {
        all.checked = n === boxes.length;
        all.indeterminate = n > 0 && n < boxes.length;
      }
    }

    if (all) {
      all.addEventListener("change", function () {
        boxes.forEach(function (box) { box.checked = all.checked; });
        update();
      });
    }
    boxes.forEach(function (box) {
      box.addEventListener("change", update);
    });
    update();
  }

  /* ------------------------------------------------------------------
     Account / My permissions: filter the long permission list.
     ------------------------------------------------------------------ */
  function setUpPermissionFilter() {
    var search = document.querySelector("[data-permission-search]");
    var customOnly = document.querySelector("[data-permission-custom-only]");
    if (!search && !customOnly) return;

    var rows = Array.prototype.slice.call(
      document.querySelectorAll("[data-permission-row]")
    );
    if (!rows.length) return;
    var counter = document.querySelector("[data-permission-filter-count]");
    var groups = Array.prototype.slice.call(
      document.querySelectorAll(".perm-group")
    );

    function update() {
      var needle = text(search && search.value);
      var onlyCustom = Boolean(customOnly && customOnly.checked);
      var shown = 0;

      rows.forEach(function (row) {
        var haystack = text(row.getAttribute("data-search"));
        var custom = row.getAttribute("data-custom") === "1";
        var visible = (!needle || haystack.indexOf(needle) !== -1)
          && (!onlyCustom || custom);
        row.hidden = !visible;
        if (visible) shown += 1;
      });

      groups.forEach(function (group) {
        var any = Array.prototype.some.call(
          group.querySelectorAll("[data-permission-row]"),
          function (row) { return !row.hidden; }
        );
        group.hidden = !any;
        if (any && (needle || onlyCustom)) group.open = true;
      });

      if (counter) {
        counter.textContent = shown === rows.length
          ? ""
          : shown + " of " + rows.length + " permissions shown";
      }
    }

    if (search) search.addEventListener("input", update);
    if (customOnly) customOnly.addEventListener("change", update);
    update();
  }

  /* ------------------------------------------------------------------
     Add-role picker: narrow the list by name, code or description.
     ------------------------------------------------------------------ */
  function setUpRoleFilter() {
    var search = document.querySelector("[data-role-search]");
    if (!search) return;
    var options = Array.prototype.slice.call(
      document.querySelectorAll("[data-role-option]")
    );
    if (!options.length) return;

    function update() {
      var needle = text(search.value);
      options.forEach(function (option) {
        var haystack = text(option.getAttribute("data-search"));
        option.hidden = Boolean(needle) && haystack.indexOf(needle) === -1;
      });
    }

    search.addEventListener("input", update);
    update();
  }

  function setUp() {
    setUpMatrixRolePicker();
    setUpBulkSelection();
    setUpPermissionFilter();
    setUpRoleFilter();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setUp, { once: true });
  } else {
    setUp();
  }
})();
