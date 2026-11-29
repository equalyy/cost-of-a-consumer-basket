/*
 * Переключатель валюты отправляет обычную CSRF-защищённую форму.
 * Пересчёт денежных значений выполняет Python, а не замена символа в браузере.
 * Без JavaScript остаётся кнопка отправки того же выбора.
 */
"use strict";
(() => {
  const form = document.getElementById("currency-form");
  if (!form) return;
  // После живого обновления корзины URL может измениться без перезагрузки заголовка.
  form.addEventListener("submit", () => {
    form.elements.next.value =
      window.location.pathname + window.location.search;
  });
  form
    .querySelector("select")
    .addEventListener("change", () => form.requestSubmit());
  document.documentElement.dataset.currencyReady = "true";
})();
