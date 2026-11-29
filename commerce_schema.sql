-- Дополнительные таблицы MVP: курсы и локальные заявки. Существующая база сохраняется.
-- Рубль — неявная базовая валюта с курсом 1; иностранные курсы задаёт пользователь.
CREATE TABLE IF NOT EXISTS exchange_rates (
 code TEXT PRIMARY KEY CHECK(code IN ('USD','EUR')),
 rub_per_unit TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
-- Заказ хранит самостоятельный снимок: удаление корзины не переписывает историю.
CREATE TABLE IF NOT EXISTS orders (
 id TEXT PRIMARY KEY CHECK(length(id)=32),
 basket_name TEXT NOT NULL, store_name TEXT NOT NULL, price_date TEXT NOT NULL,
 currency_code TEXT NOT NULL CHECK(currency_code IN ('RUB','USD','EUR')),
 rub_per_unit TEXT NOT NULL,
 recipient TEXT NOT NULL, phone TEXT NOT NULL, address TEXT NOT NULL,
 delivery_date TEXT, comment TEXT NOT NULL,
 delivery_cents INTEGER NOT NULL CHECK(delivery_cents>=0),
 subtotal_cents INTEGER NOT NULL CHECK(subtotal_cents>=0),
 total_cents INTEGER NOT NULL CHECK(total_cents=subtotal_cents+delivery_cents),
 created_at TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('new','completed','cancelled'))
);
-- Позиции связаны с заказом, но не с изменяемым справочником продуктов.
CREATE TABLE IF NOT EXISTS order_lines (
 order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
 position INTEGER NOT NULL CHECK(position>0),
 product_name TEXT NOT NULL, unit TEXT NOT NULL CHECK(unit IN ('кг','л','шт.')),
 quantity TEXT NOT NULL,
 unit_rub_cents INTEGER NOT NULL CHECK(unit_rub_cents>0),
 PRIMARY KEY(order_id,position)
);
