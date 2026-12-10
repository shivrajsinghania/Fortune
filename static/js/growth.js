/* Growth Analytics page controller integrated with FortuneRouter & Chart.js */
(function () {
  const CHART_JS_URL = "https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js";
  let chartJsPromise = null;
  let chartInstance = null;
  let activeDays = 7;
  let rangeClickHandlers = [];

  function loadChartJs() {
    if (typeof window.Chart !== "undefined") {
      return Promise.resolve(window.Chart);
    }
    if (chartJsPromise) {
      return chartJsPromise;
    }
    chartJsPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = CHART_JS_URL;
      script.async = true;
      script.onload = () => resolve(window.Chart);
      script.onerror = () => {
        chartJsPromise = null;
        reject(new Error("Failed to load Chart.js"));
      };
      document.head.appendChild(script);
    });
    return chartJsPromise;
  }

  function destroyChart() {
    if (chartInstance) {
      chartInstance.destroy();
      chartInstance = null;
    }
    const canvas = document.getElementById("growthChart");
    if (canvas && typeof window.Chart !== "undefined" && typeof window.Chart.getChart === "function") {
      const existing = window.Chart.getChart(canvas);
      if (existing) existing.destroy();
    }
  }

  function generateFallbackLabels(days) {
    const labels = [];
    const now = new Date();
    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(now);
      d.setDate(now.getDate() - i);
      labels.push(d.toLocaleDateString(undefined, { month: "short", day: "numeric" }));
    }
    return labels;
  }

  function normalizeMetrics(payload, days) {
    const labels =
      (payload && (payload.labels || payload.dates)) || generateFallbackLabels(days);
    const len = labels.length;
    const zeros = () => new Array(len).fill(0);

    const views =
      (payload && (payload.profile_views || payload.views)) || zeros();
    const likes =
      (payload && (payload.likes || payload.total_likes)) || zeros();
    const comments =
      (payload && (payload.comments || payload.total_comments)) || zeros();

    return { labels, views, likes, comments };
  }

  function setStatus(text) {
    const statusEl = document.getElementById("growthChartStatus");
    if (!statusEl) return;
    if (text) {
      statusEl.textContent = text;
      statusEl.style.display = "block";
    } else {
      statusEl.textContent = "";
      statusEl.style.display = "none";
    }
  }

  function updateRangeButtons(selectedDays) {
    document.querySelectorAll(".growth-range-btn").forEach((btn) => {
      const isSelected = Number(btn.dataset.days) === Number(selectedDays);
      btn.classList.toggle("is-active", isSelected);
      if (isSelected) {
        btn.style.border = "1px solid rgba(0,255,204,0.35)";
        btn.style.background = "rgba(0,255,204,0.16)";
        btn.style.color = "#00ffcc";
      } else {
        btn.style.border = "1px solid rgba(255,255,255,0.12)";
        btn.style.background = "rgba(255,255,255,0.05)";
        btn.style.color = "#94a3b8";
      }
    });
  }

  async function renderGrowthChart(days) {
    const canvas = document.getElementById("growthChart");
    if (!canvas) return;

    setStatus("Loading analytics...");

    let metricsPayload = null;
    try {
      metricsPayload = await window.apiFetch(`/api/growth-metrics?days=${encodeURIComponent(days)}`);
      setStatus("");
    } catch (_) {
      setStatus("Showing baseline activity (detailed time-series unavailable)");
    }

    let ChartLib;
    try {
      ChartLib = await loadChartJs();
    } catch (err) {
      setStatus("Unable to load analytics chart library.");
      return;
    }

    // Ensure canvas is still mounted after async fetches
    const liveCanvas = document.getElementById("growthChart");
    if (!liveCanvas) return;

    destroyChart();

    const { labels, views, likes, comments } = normalizeMetrics(metricsPayload, days);
    const ctx = liveCanvas.getContext("2d");

    const tealGrad = ctx.createLinearGradient(0, 0, 0, 220);
    tealGrad.addColorStop(0, "rgba(0, 255, 204, 0.32)");
    tealGrad.addColorStop(1, "rgba(0, 255, 204, 0.0)");

    const blueGrad = ctx.createLinearGradient(0, 0, 0, 220);
    blueGrad.addColorStop(0, "rgba(56, 189, 248, 0.25)");
    blueGrad.addColorStop(1, "rgba(56, 189, 248, 0.0)");

    chartInstance = new ChartLib(ctx, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Profile Views",
            data: views,
            borderColor: "#00ffcc",
            backgroundColor: tealGrad,
            borderWidth: 2.5,
            pointRadius: days <= 7 ? 3 : 1.5,
            pointHoverRadius: 5,
            tension: 0.35,
            fill: true,
          },
          {
            label: "Likes",
            data: likes,
            borderColor: "#38bdf8",
            backgroundColor: blueGrad,
            borderWidth: 2,
            pointRadius: days <= 7 ? 3 : 1.5,
            pointHoverRadius: 5,
            tension: 0.35,
            fill: true,
          },
          {
            label: "Comments",
            data: comments,
            borderColor: "#a78bfa",
            backgroundColor: "transparent",
            borderWidth: 2,
            borderDash: [4, 4],
            pointRadius: days <= 7 ? 2.5 : 1,
            pointHoverRadius: 4,
            tension: 0.35,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: {
          mode: "index",
          intersect: false,
        },
        plugins: {
          legend: {
            display: true,
            labels: {
              color: "#cbd5e1",
              boxWidth: 10,
              usePointStyle: true,
              font: { size: 11 },
            },
          },
          tooltip: {
            backgroundColor: "rgba(15, 23, 42, 0.95)",
            titleColor: "#f8fafc",
            bodyColor: "#cbd5e1",
            borderColor: "rgba(255, 255, 255, 0.12)",
            borderWidth: 1,
            padding: 10,
          },
        },
        scales: {
          x: {
            grid: { color: "rgba(255, 255, 255, 0.05)" },
            ticks: { color: "#94a3b8", maxTicksLimit: 7, font: { size: 11 } },
          },
          y: {
            beginAtZero: true,
            grid: { color: "rgba(255, 255, 255, 0.06)" },
            ticks: { color: "#94a3b8", precision: 0, font: { size: 11 } },
          },
        },
      },
    });
  }

  function initGrowthPage() {
    const root = document.getElementById("growthPageRoot");
    if (!root) return;

    activeDays = 7;
    updateRangeButtons(activeDays);

    rangeClickHandlers = [];
    document.querySelectorAll(".growth-range-btn").forEach((btn) => {
      const handler = () => {
        const days = Number(btn.dataset.days) || 7;
        if (days === activeDays && chartInstance) return;
        activeDays = days;
        updateRangeButtons(days);
        renderGrowthChart(days);
      };
      btn.addEventListener("click", handler);
      rangeClickHandlers.push({ btn, handler });
    });

    renderGrowthChart(activeDays);
  }

  function cleanupGrowthPage() {
    rangeClickHandlers.forEach(({ btn, handler }) => {
      btn.removeEventListener("click", handler);
    });
    rangeClickHandlers = [];
    destroyChart();
  }

  if (window.FortuneRouter) {
    window.FortuneRouter.registerPage("growth", {
      init: initGrowthPage,
      cleanup: cleanupGrowthPage,
    });
  }
})();
