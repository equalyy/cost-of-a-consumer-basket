/*
 * Адаптивная навигация «Сметрики»: раскрывает те же ссылки на небольшом экране.
 * Скрипт управляет только отображением меню, не обрабатывает формы и данные.
 * Если JavaScript недоступен, ссылки остаются видимыми благодаря резервным CSS-правилам.
 */
"use strict";

(() => {
  const toggle = document.getElementById("nav-toggle");
  const navigation = document.getElementById("main-navigation");
  if (!toggle || !navigation) return;

  // Один источник состояния для CSS, кнопки и вспомогательных технологий.
  function setOpen(open) {
    navigation.dataset.open = String(open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Закрыть меню" : "Открыть меню");
  }

  setOpen(false);
  document.documentElement.dataset.navReady = "true";
  toggle.addEventListener("click", () => {
    setOpen(toggle.getAttribute("aria-expanded") !== "true");
  });
  navigation.addEventListener("click", (event) => {
    if (event.target.closest("a")) setOpen(false);
  });
  document.addEventListener("keydown", (event) => {
    if (
      event.key === "Escape" &&
      toggle.getAttribute("aria-expanded") === "true"
    ) {
      setOpen(false);
      toggle.focus();
    }
  });
  // При возвращении к широкой версии закрываем состояние мобильного меню.
  window
    .matchMedia("(min-width: 1024px)")
    .addEventListener("change", (event) => {
      if (event.matches) setOpen(false);
    });
})();
