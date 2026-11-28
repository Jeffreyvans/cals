(function () {
  "use strict";
  var PREFIX = "vanpere-offline:";

  function userKey() {
    var b = document.body;
    return b ? (b.getAttribute("data-snapshot-user") || "") : "";
  }

  function storageKey(kind) {
    var u = userKey();
    return PREFIX + (u ? u + ":" : "anon:") + kind;
  }

  function clearAll() {
    try {
      var keys = [];
      for (var i = 0; i < localStorage.length; i++) {
        var k = localStorage.key(i);
        if (k && k.indexOf(PREFIX) === 0) keys.push(k);
      }
      keys.forEach(function (k) { localStorage.removeItem(k); });
    } catch (e) {}
  }

  function saveSnapshots() {
    var u = userKey();
    if (!u) return;
    document.querySelectorAll("script[data-offline-snapshot]").forEach(function (el) {
      var kind = el.getAttribute("data-offline-snapshot");
      if (!kind) return;
      try {
        var payload = JSON.parse(el.textContent || "{}");
        payload.saved_at = new Date().toISOString();
        localStorage.setItem(storageKey(kind), JSON.stringify(payload));
      } catch (e) {}
    });
  }

  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function renderList(items, fields) {
    if (!items || !items.length) return "<p class='muted'>No data saved.</p>";
    var html = "<ul>";
    items.forEach(function (it) {
      html += "<li>" + fields.map(function (f) { return escapeHtml(it[f] || ""); }).filter(Boolean).join(" · ") + "</li>";
    });
    html += "</ul>";
    return html;
  }

  function renderOffline() {
    var host = document.getElementById("offline-snapshots");
    if (!host) return;
    var kinds = [
      {kind: "timetable", title: "Last saved timetable"},
      {kind: "results", title: "Last saved results summary"}
    ];
    var found = false;
    kinds.forEach(function (k) {
      var raw = null;
      try { raw = localStorage.getItem(PREFIX + "anon:" + k.kind); } catch (e) {}
      // also look for any user-keyed snapshot
      if (!raw) {
        try {
          for (var i = 0; i < localStorage.length; i++) {
            var key = localStorage.key(i);
            if (key && key.indexOf(PREFIX) !== -1 && key.slice(-k.kind.length - 1) === ":" + k.kind) {
              raw = localStorage.getItem(key); break;
            }
          }
        } catch (e) {}
      }
      if (!raw) return;
      found = true;
      var data;
      try { data = JSON.parse(raw); } catch (e) { return; }
      var section = document.createElement("section");
      section.className = "card";
      var h = "<h2>" + escapeHtml(k.title) + "</h2>";
      if (data.saved_at) h += "<p class='muted'>Saved on this device: " + escapeHtml(data.saved_at) + "</p>";
      if (data.note) h += "<p class='muted'>" + escapeHtml(data.note) + "</p>";
      if (k.kind === "timetable") {
        h += renderList(data.items || [], ["when", "title", "venue"]);
      } else {
        h += renderList(data.items || [], ["label", "value"]);
        if (data.gpa) h += "<p><strong>GPA:</strong> " + escapeHtml(data.gpa) + "</p>";
      }
      section.innerHTML = h;
      host.appendChild(section);
    });
    if (!found) host.innerHTML = "<p class='muted'>No saved timetable or results summary on this device. Open your timetable or results while online to save a copy for offline use.</p>";
    var clearBtn = document.getElementById("offline-snapshots-clear");
    if (clearBtn) clearBtn.addEventListener("click", function () { clearAll(); host.innerHTML = "<p class='muted'>Saved offline data cleared.</p>"; });
  }

  var path = window.location.pathname || "";
  if (path === "/login/" || path.indexOf("/logout") !== -1) clearAll();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { saveSnapshots(); renderOffline(); });
  } else {
    saveSnapshots(); renderOffline();
  }
})();
