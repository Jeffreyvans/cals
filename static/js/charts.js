/* Local Chart.js renderer for the few pages that show a chart.
 *
 * Chart.js is only loaded on those pages (see templates). Datasets are
 * rendered by Django into data attributes as JSON so this file never fetches
 * data and no inline script is needed. The matching table in the same card is
 * always available, including in low-data mode.
 */
(function () {
  "use strict";

  var PALETTE = {
    coral: "#F28B68",
    teal: "#55A99B",
    lavender: "#A99AE8",
    gold: "#F2C66D",
    blue: "#8CB9DD",
    navy: "#243B53"
  };
  var ORDER = ["navy", "coral", "teal", "lavender", "gold", "blue"];

  function parse(value, fallback) {
    if (!value) return fallback;
    try {
      var parsed = JSON.parse(value);
      return parsed === null ? fallback : parsed;
    } catch (error) {
      return fallback;
    }
  }

  function isDark() {
    return document.documentElement.classList.contains("dark");
  }

  function ink() {
    return getComputedStyle(document.documentElement)
      .getPropertyValue("--color-ink").trim() || (isDark() ? "#F5F1E8" : "#243B53");
  }

  function line() {
    return getComputedStyle(document.documentElement)
      .getPropertyValue("--color-line").trim() || (isDark() ? "#34495e" : "#DCE3E8");
  }

  function colour(name) {
    return PALETTE[name] || PALETTE.navy;
  }

  function colourList(count) {
    var out = [];
    for (var index = 0; index < count; index += 1) {
      out.push(colour(ORDER[index % ORDER.length]));
    }
    return out;
  }

  function alpha(hex, amount) {
    var value = hex.replace("#", "");
    if (value.length !== 6) return hex;
    var r = parseInt(value.slice(0, 2), 16);
    var g = parseInt(value.slice(2, 4), 16);
    var b = parseInt(value.slice(4, 6), 16);
    return "rgba(" + r + ", " + g + ", " + b + ", " + amount + ")";
  }

  function configFor(canvas) {
    var type = canvas.getAttribute("data-chart") || "bar";
    var labels = parse(canvas.getAttribute("data-chart-labels"), []);
    var values = parse(canvas.getAttribute("data-chart-values"), []);
    var label = canvas.getAttribute("data-chart-label") || "Total";
    var horizontal = canvas.hasAttribute("data-chart-horizontal");
    var kind = canvas.getAttribute("data-chart-kind") || "";
    var currency = canvas.getAttribute("data-chart-currency") || "";
    var indexAxis = horizontal ? "y" : "x";
    var baseColor = colour(canvas.getAttribute("data-chart-colour") || ORDER[0]);

    function formatValue(value) {
      if (currency) {
        try {
          return currency + Number(value).toLocaleString(undefined, {
            maximumFractionDigits: 2
          });
        } catch (error) {
          return currency + value;
        }
      }
      try { return Number(value).toLocaleString(); } catch (error) { return value; }
    }

    if (type === "doughnut" || type === "pie") {
      return {
        type: type,
        data: {
          labels: labels,
          datasets: [{
            label: label,
            data: values,
            backgroundColor: colourList(values.length),
            borderColor: isDark() ? "#1b3043" : "#FFFFFF",
            borderWidth: 2
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: type === "doughnut" ? "62%" : undefined,
          plugins: {
            legend: { position: "bottom", labels: { color: ink(), usePointStyle: true } },
            tooltip: { callbacks: { label: function (item) {
              return item.label + ": " + formatValue(item.parsed);
            } } }
          }
        }
      };
    }

    if (type === "line") {
      return {
        type: "line",
        data: {
          labels: labels,
          datasets: [{
            label: label,
            data: values,
            borderColor: baseColor,
            backgroundColor: alpha(baseColor, 0.16),
            fill: true,
            tension: 0.35,
            pointRadius: 3,
            pointHoverRadius: 5,
            pointBackgroundColor: baseColor
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { label: function (item) {
              return label + ": " + formatValue(item.parsed.y);
            } } }
          },
          scales: {
            x: { grid: { display: false }, ticks: { color: ink() } },
            y: { beginAtZero: true, grid: { color: line() }, ticks: {
              color: ink(),
              callback: function (value) { return formatValue(value); }
            } }
          }
        }
      };
    }

    var barColours = kind === "categorical"
      ? colourList(values.length)
      : alpha(baseColor, 0.9);

    return {
      type: "bar",
      data: {
        labels: labels,
        datasets: [{
          label: label,
          data: values,
          backgroundColor: barColours,
          hoverBackgroundColor: kind === "categorical" ? colourList(values.length) : baseColor,
          borderRadius: 6,
          maxBarThickness: 42
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        indexAxis: indexAxis,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (item) {
            var value = horizontal ? item.parsed.x : item.parsed.y;
            return label + ": " + formatValue(value);
          } } }
        },
        scales: {
          x: {
            beginAtZero: true,
            grid: { color: horizontal ? line() : "transparent" },
            ticks: {
              color: ink(),
              callback: horizontal ? function (value) { return formatValue(value); } : undefined
            }
          },
          y: {
            beginAtZero: true,
            grid: { color: horizontal ? "transparent" : line() },
            ticks: {
              color: ink(),
              callback: !horizontal ? function (value) { return formatValue(value); } : undefined
            }
          }
        }
      }
    };
  }

  function boot() {
    if (!window.Chart) return;
    var charts = [];
    Array.prototype.slice.call(document.querySelectorAll("canvas[data-chart]")).forEach(
      function (canvas) {
        try {
          charts.push(new window.Chart(canvas, configFor(canvas)));
        } catch (error) {
          /* Leave the table fallback visible if a chart cannot be drawn. */
        }
      }
    );
    if (!charts.length) return;

    /* Redraw labels when the colour theme changes. */
    var observer = new MutationObserver(function () {
      charts.forEach(function (chart) {
        try {
          chart.options.plugins.legend.labels.color = ink();
          if (chart.options.scales && chart.options.scales.x) chart.options.scales.x.ticks.color = ink();
          if (chart.options.scales && chart.options.scales.y) chart.options.scales.y.ticks.color = ink();
          chart.update("none");
        } catch (error) { /* optional */ }
      });
    });
    observer.observe(document.documentElement, {
      attributes: true, attributeFilter: ["data-theme", "class"]
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
