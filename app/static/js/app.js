function cssVar(name, fallback) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function renderLineChart(id, label, values, labels, color, reverse = false) {
  const el = document.getElementById(id);
  if (!el) return;
  const context = el.getContext('2d');
  new Chart(context, {
    type: 'line',
    data: {
      labels,
      datasets: [{
        label,
        data: values,
        borderColor: color,
        backgroundColor: color + '22',
        tension: 0.25,
        fill: true,
        spanGaps: true,
        pointRadius: 0,
        pointHoverRadius: 3,
        borderWidth: 2
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: {
          ticks: { color: cssVar('--chart-text', '#c4d6ee') },
          grid: { color: cssVar('--chart-grid', 'rgba(126, 176, 255, 0.14)') }
        },
        y: {
          reverse,
          ticks: { color: cssVar('--chart-text', '#c4d6ee') },
          grid: { color: cssVar('--chart-grid', 'rgba(126, 176, 255, 0.14)') }
        }
      },
      plugins: {
        legend: {
          display: true,
          labels: { color: cssVar('--chart-text', '#c4d6ee') }
        }
      }
    }
  });
}

document.addEventListener('DOMContentLoaded', () => {
  if (window.Chart) {
    Chart.defaults.color = cssVar('--chart-text', '#c4d6ee');
    Chart.defaults.borderColor = cssVar('--chart-grid', 'rgba(126, 176, 255, 0.14)');
    Chart.defaults.font.family = '"Avenir Next", "Segoe UI", "Helvetica Neue", Arial, sans-serif';
  }

  const sessions = document.getElementById('sessions-chart');
  if (sessions) {
    const payload = JSON.parse(sessions.dataset.series);
    renderLineChart('sessions-chart', 'GA4 sessions', payload.sessions, payload.labels, cssVar('--accent-cyan', '#52e7ff'));
    renderLineChart('clicks-chart', 'GSC clicks', payload.clicks, payload.labels, cssVar('--accent-blue', '#5282ff'));
    renderLineChart('impressions-chart', 'GSC impressions', payload.impressions, payload.labels, cssVar('--accent-amber', '#ffb45c'));
    renderLineChart('position-chart', 'GSC average position', payload.position, payload.labels, cssVar('--accent-coral', '#ff6f61'), true);
  }

  const cannibalizationChart = document.getElementById('cannibalization-query-chart');
  if (cannibalizationChart) {
    const payload = JSON.parse(cannibalizationChart.dataset.series);
    new Chart(cannibalizationChart.getContext('2d'), {
      type: 'line',
      data: {
        labels: payload.labels,
        datasets: payload.datasets.map(dataset => ({
          ...dataset,
          borderWidth: dataset.borderWidth || 2,
          tension: 0.25,
          fill: false,
          spanGaps: true,
          pointRadius: 0,
          pointHoverRadius: 3
        }))
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        scales: {
          x: {
            ticks: { color: cssVar('--chart-text', '#c4d6ee') },
            grid: { color: cssVar('--chart-grid', 'rgba(126, 176, 255, 0.14)') }
          },
          y: {
            beginAtZero: true,
            ticks: { color: cssVar('--chart-text', '#c4d6ee') },
            grid: { color: cssVar('--chart-grid', 'rgba(126, 176, 255, 0.14)') }
          }
        },
        plugins: {
          legend: {
            display: true,
            labels: { color: cssVar('--chart-text', '#c4d6ee') }
          }
        }
      }
    });
  }
});
