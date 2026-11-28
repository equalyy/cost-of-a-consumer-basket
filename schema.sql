-- Схема БД SQLite. Её читает app.py при открытии.
-- IF NOT EXISTS бережёт прежние таблицы и данные; проверка внешних ключей включена.
PRAGMA foreign_keys = ON;
-- Продукты: ID, уникальное название и единица (кг, л или шт.).
CREATE TABLE IF NOT EXISTS products (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, unit TEXT NOT NULL CHECK(unit IN ('кг','л','шт.'))
);
-- Магазины: ID и уникальное название.
CREATE TABLE IF NOT EXISTS stores (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
-- Корзины: ID и уникальное название; продукты приведены в items.
CREATE TABLE IF NOT EXISTS baskets (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
-- Позиции: ID корзины, ID продукта и объём покупки; quantity читает Decimal.
-- UNIQUE запрещает повтор продукта; ON DELETE CASCADE убирает позиции при удалении корзины.
CREATE TABLE IF NOT EXISTS items (
 id INTEGER PRIMARY KEY, basket_id INTEGER NOT NULL REFERENCES baskets(id) ON DELETE CASCADE,
 product_id INTEGER NOT NULL REFERENCES products(id), quantity TEXT NOT NULL,
 UNIQUE(basket_id, product_id)
);
-- Цены: ID магазина и продукта, дата ISO и цена > 0 в целых копейках.
-- UNIQUE запрещает повтор ID магазина, ID продукта и даты.
CREATE TABLE IF NOT EXISTS prices (
 id INTEGER PRIMARY KEY, store_id INTEGER NOT NULL REFERENCES stores(id),
 product_id INTEGER NOT NULL REFERENCES products(id), date TEXT NOT NULL,
 cents INTEGER NOT NULL CHECK(cents > 0), UNIQUE(store_id, product_id, date)
);
-- price_lookup: выбор цены продукта в магазине по дате.
CREATE INDEX IF NOT EXISTS price_lookup ON prices(store_id, product_id, date);
-- Служебные отметки примеров и код проверки перед удалением.
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
