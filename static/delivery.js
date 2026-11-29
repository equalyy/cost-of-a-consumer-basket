/*
 * Предварительный итог доставки: точные целые сотые через BigInt, без двоичных дробей.
 * Этот итог служит подсказкой: перед сохранением сервер повторяет расчёт через Decimal.
 */
"use strict";
(() => {
  const form = document.getElementById("delivery-form");
  if (!form) return;
  const fee = form.elements.delivery_fee;
  const subtotal = BigInt(form.dataset.subtotalCents);
  const symbol = form.dataset.symbol;

  // Количество сотых получается из строки, а не умножением Number на 100.
  function cents(raw) {
    if (!/^\d+(?:[.,]\d{0,2})?$/.test(raw)) return null;
    const [whole, fraction = ""] = raw.replace(",", ".").split(".");
    return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
  }
  // Форматирование не переводит большое целое в неточный JavaScript Number.
  function money(value) {
    const whole = String(value / 100n).replace(
      /\B(?=(\d{3})+(?!\d))/g,
      "\u202f",
    );
    return `${whole},${String(value % 100n).padStart(2, "0")} ${symbol}`;
  }
  // При любом вводе обновляет обе суммы; неполное или неверное число показывает прочерком.
  function update() {
    const value = cents(fee.value);
    const valid = value !== null && value <= 100000000n;
    document.getElementById("delivery-fee-display").textContent = valid
      ? money(value)
      : "—";
    document.getElementById("delivery-total-display").textContent = valid
      ? money(subtotal + value)
      : "—";
  }
  fee.addEventListener("input", update);
  update();
})();
