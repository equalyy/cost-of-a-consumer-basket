"use strict";

document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

const chartData = document.getElementById("chart-data");
if (chartData && window.Chart) {
  const data = JSON.parse(chartData.textContent);
  const currency = new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency: "RUB",
  });
  Chart.defaults.font.family =
    "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
  Chart.defaults.font.size = 12;
  Chart.defaults.color = "#91909f";
  const commonOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { intersect: false, mode: "index" },
    plugins: {
      legend: { display: false },
      tooltip: {
        backgroundColor: "#292438",
        padding: 13,
        cornerRadius: 10,
        callbacks: {
          label: (context) =>
            `${context.dataset.label || context.label}: ${currency.format(context.parsed.y)}`,
        },
      },
    },
    scales: {
      x: {
        grid: { display: false },
        border: { display: false },
        ticks: { color: "#666174" },
      },
      y: {
        beginAtZero: true,
        border: { display: false },
        grid: { color: "#efedf4", drawTicks: false },
        ticks: {
          padding: 12,
          maxTicksLimit: 5,
          callback: (value) => new Intl.NumberFormat("ru-RU").format(value),
        },
      },
    },
  };
  const bar = document.getElementById("comparison-chart");
  if (bar) {
    new Chart(bar, {
      type: "bar",
      data: {
        labels: data.labels,
        datasets: [
          {
            data: data.values,
            backgroundColor: data.complete.map((complete, index) =>
              !complete
                ? "#e9e5f2"
                : data.ids[index] === data.best
                  ? "#7850e9"
                  : "#b29ae9",
            ),
            borderRadius: 7,
            maxBarThickness: 92,
            categoryPercentage: 0.65,
          },
        ],
      },
      options: {
        ...commonOptions,
        plugins: {
          ...commonOptions.plugins,
          tooltip: {
            ...commonOptions.plugins.tooltip,
            callbacks: {
              label: (context) => currency.format(context.parsed.y),
              afterLabel: (context) =>
                data.complete[context.dataIndex]
                  ? "Полная корзина"
                  : "Сумма известных позиций",
            },
          },
        },
        layout: { padding: { top: 25 } },
      },
      plugins: [
        {
          id: "valueLabels",
          afterDatasetsDraw(chart) {
            const { ctx } = chart;
            ctx.save();
            ctx.font = "600 13px Segoe UI, sans-serif";
            ctx.textAlign = "center";
            chart.getDatasetMeta(0).data.forEach((element, index) => {
              ctx.fillStyle = data.complete[index] ? "#4b405c" : "#9991a6";
              ctx.fillText(
                currency.format(data.values[index]),
                element.x,
                element.y - 12,
              );
            });
            ctx.restore();
          },
        },
      ],
    });
  }
  const line = document.getElementById("dynamics-chart");
  if (line) {
    const colors = ["#7850e9", "#34a591", "#e4a452", "#6685d9", "#cc74a4"];
    new Chart(line, {
      type: "line",
      data: {
        labels: data.labels.map((value) =>
          new Date(value + "T12:00:00").toLocaleDateString("ru-RU"),
        ),
        datasets: data.datasets.map((dataset, index) => ({
          ...dataset,
          borderColor: colors[index % colors.length],
          backgroundColor: colors[index % colors.length],
          tension: 0,
          borderWidth: 3,
          pointRadius: 5,
          pointHoverRadius: 7,
          pointBorderWidth: 3,
          pointBorderColor: "#fff",
          spanGaps: false,
        })),
      },
      options: {
        ...commonOptions,
        plugins: {
          ...commonOptions.plugins,
          legend: {
            display: true,
            position: "bottom",
            labels: { usePointStyle: true, padding: 24, boxHeight: 7 },
          },
        },
      },
    });
  }
}
