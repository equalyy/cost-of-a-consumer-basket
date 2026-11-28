/*
 * Переключение тёмной и светлой темы. Подключается в head до отображения страницы.
 * Предпочтение хранится только в localStorage; товары и цены находятся в SQLite.
 */
"use strict";

(() => {
  // Атрибут data-theme на html выбирает правила из theme.css.
  const root = document.documentElement;
  let savedTheme;
  try {
    savedTheme = localStorage.getItem("basket-theme");
  } catch {
    // Переключатель работает и при недоступном хранилище браузера.
  }
  // Учитываем сохранённый выбор; при первом посещении включается тёмная тема.
  root.dataset.theme = ["light", "dark"].includes(savedTheme)
    ? savedTheme
    : "dark";

  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.getElementById("theme-toggle");
    const label = document.getElementById("theme-label");
    if (!toggle) return;
    // Обновляет подпись переключателя, подсказку и aria-атрибуты для доступности.
    function updateButton() {
      const dark = root.dataset.theme === "dark";
      label.textContent = dark ? "Тёмная" : "Светлая";
      toggle.setAttribute("aria-pressed", String(dark));
      const action = dark ? "Включить светлую тему" : "Включить тёмную тему";
      toggle.setAttribute("aria-label", action);
      toggle.title = action;
    }
    updateButton();
    // Переключает тему, сохраняет выбор и уведомляет графики событием themechange.
    toggle.addEventListener("click", () => {
      root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
      try {
        localStorage.setItem("basket-theme", root.dataset.theme);
      } catch {
        // При запрете хранилища выбор действует до перезагрузки этой страницы.
      }
      updateButton();
      window.dispatchEvent(new Event("themechange"));
    });
  });
})();
