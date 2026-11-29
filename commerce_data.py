# Переносимые курсы и неизменяемые снимки заказов для формата экспорта версии 2.
# Здесь нет HTTP: функции используются и сервером оформления, и импортом файлов.

from datetime import date, datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

from currency import CURRENCIES, parse_rate

COMMERCE_COLUMNS = {
    "exchange_rates": ["code", "rub_per_unit", "updated_at"],
    "orders": [
        "id",
        "basket_name",
        "store_name",
        "price_date",
        "currency_code",
        "rub_per_unit",
        "recipient",
        "phone",
        "address",
        "delivery_date",
        "comment",
        "delivery_cents",
        "subtotal_cents",
        "total_cents",
        "created_at",
        "status",
    ],
    "order_lines": [
        "order_id",
        "position",
        "product_name",
        "unit",
        "quantity",
        "unit_rub_cents",
    ],
}
STATUSES = {"new": "Новая", "completed": "Завершена", "cancelled": "Отменена"}
MAX_INTEGER = 9223372036854775807


# Итог заказа считается по исходным количествам и рублёвым ценам, затем округляется один раз.
def subtotal_cents(lines, rate):
    rubles = sum(
        (
            Decimal(line["quantity"]) * Decimal(line["unit_rub_cents"]) / 100
            for line in lines
        ),
        Decimal(0),
    )
    result = int(
        (rubles / Decimal(rate) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    )
    if not 0 <= result <= MAX_INTEGER:
        raise ValueError("Сумма слишком велика для выбранного курса.")
    return result


# Сохраняем формат телефона, проверяя количество цифр, а не конкретного оператора или страну.
def checked_phone(raw):
    raw = str(raw or "").strip()
    if (
        not re.fullmatch(r"\+?[\d ()-]{7,32}", raw)
        or not 7 <= len(re.sub(r"\D", "", raw)) <= 15
    ):
        raise ValueError(
            "Укажите телефон с 7–15 цифрами; допустимы +, пробелы, скобки и дефисы."
        )
    return raw


# Текстовые ограничения общие для формы заказа и переносимых файлов.
def checked_text(raw, label, maximum, minimum=1):
    if not isinstance(raw, str) or not minimum <= len(raw.strip()) <= maximum:
        raise ValueError(f"{label}: от {minimum} до {maximum} символов.")
    return raw.strip()


# Исторические временные события обязательно содержат часовой пояс.
def checked_timestamp(raw):
    try:
        parsed = datetime.fromisoformat(str(raw))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
        # Единый UTC обеспечивает правильный порядок истории после импорта разных часовых поясов.
        parsed = parsed.astimezone(timezone.utc)
        parsed.astimezone(timezone(timedelta(hours=3)))
        return parsed.isoformat(timespec="seconds")
    except (ValueError, TypeError, OverflowError):
        raise ValueError(
            "Дата события должна быть ISO-датой со временем и часовым поясом."
        )


# Все денежные целые поля проверяются до передачи в SQLite: bool и дроби недопустимы.
def checked_integer(raw, label, minimum=0):
    if (
        isinstance(raw, bool)
        or not re.fullmatch(r"\d+", str(raw))
        or not minimum <= int(raw) <= MAX_INTEGER
    ):
        raise ValueError(f"{label}: недопустимое целое значение.")
    return int(raw)


# Проверяет дополнительные разделы целиком, включая суммы и принадлежность каждой позиции заказу.
def validate_commerce(data, positive_decimal, parse_date):
    result = {table: [] for table in COMMERCE_COLUMNS}
    for table, columns in COMMERCE_COLUMNS.items():
        if not isinstance(data.get(table), list):
            raise ValueError(f"Отсутствует раздел {table} формата версии 2.")
        seen = set()
        for index, source in enumerate(data[table], 1):
            location = (
                source.get("_location", f"{table}, запись {index}")
                if isinstance(source, dict)
                else f"{table}, запись {index}"
            )
            try:
                if not isinstance(source, dict) or any(
                    key not in source for key in columns
                ):
                    raise ValueError("Не заполнены обязательные поля.")
                row = {key: source[key] for key in columns}
                if table == "exchange_rates":
                    if row["code"] not in ("USD", "EUR"):
                        raise ValueError(
                            "Курс задаётся для USD или EUR; RUB всегда равен 1."
                        )
                    row["rub_per_unit"] = str(parse_rate(row["rub_per_unit"]))
                    row["updated_at"] = checked_timestamp(row["updated_at"])
                    key = row["code"]
                elif table == "orders":
                    if not isinstance(row["id"], str) or not re.fullmatch(
                        r"[0-9a-f]{32}", row["id"]
                    ):
                        raise ValueError("Неверный идентификатор заявки.")
                    if (
                        row["currency_code"] not in CURRENCIES
                        or row["status"] not in STATUSES
                    ):
                        raise ValueError("Неверная валюта или статус заявки.")
                    row["rub_per_unit"] = str(parse_rate(row["rub_per_unit"]))
                    if (
                        row["currency_code"] == "RUB"
                        and Decimal(row["rub_per_unit"]) != 1
                    ):
                        raise ValueError("Рублёвая заявка должна иметь курс 1.")
                    for field, maximum in [
                        ("basket_name", 80),
                        ("store_name", 80),
                        ("recipient", 100),
                        ("address", 500),
                    ]:
                        row[field] = checked_text(row[field], field, maximum)
                    row["phone"] = checked_phone(row["phone"])
                    row["comment"] = checked_text(
                        row["comment"] or "", "Комментарий", 1000, 0
                    )
                    row["price_date"] = parse_date(str(row["price_date"]))
                    value = row["delivery_date"]
                    row["delivery_date"] = (
                        parse_date(
                            value.isoformat() if isinstance(value, date) else str(value)
                        )
                        if value
                        else None
                    )
                    row["created_at"] = checked_timestamp(row["created_at"])
                    for field in ("delivery_cents", "subtotal_cents", "total_cents"):
                        row[field] = checked_integer(row[field], field)
                    if (
                        row["total_cents"]
                        != row["subtotal_cents"] + row["delivery_cents"]
                    ):
                        raise ValueError(
                            "Общий итог не совпадает с товарами и доставкой."
                        )
                    key = row["id"]
                else:
                    if not isinstance(row["order_id"], str) or not re.fullmatch(
                        r"[0-9a-f]{32}", row["order_id"]
                    ):
                        raise ValueError("Неверная ссылка на заявку.")
                    row["position"] = checked_integer(row["position"], "Позиция", 1)
                    row["product_name"] = checked_text(
                        row["product_name"], "Продукт", 80
                    )
                    if row["unit"] not in ("кг", "л", "шт."):
                        raise ValueError("Неверная единица измерения.")
                    row["quantity"] = str(
                        positive_decimal(str(row["quantity"]), "Количество")
                    )
                    row["unit_rub_cents"] = checked_integer(
                        row["unit_rub_cents"], "Цена", 1
                    )
                    if row["unit_rub_cents"] > 100000000:
                        raise ValueError("Цена за единицу превышает допустимый предел.")
                    key = (row["order_id"], row["position"])
                if key in seen:
                    raise ValueError("Запись повторяется.")
                seen.add(key)
                result[table].append(row)
            except (ValueError, TypeError, InvalidOperation) as error:
                raise ValueError(f"{location} — {error}") from error
    orders = {row["id"]: row for row in result["orders"]}
    lines = {key: [] for key in orders}
    for row in result["order_lines"]:
        if row["order_id"] not in orders:
            raise ValueError("Позиция ссылается на отсутствующую заявку.")
        lines[row["order_id"]].append(row)
    for key, order in orders.items():
        if (
            not lines[key]
            or subtotal_cents(lines[key], order["rub_per_unit"])
            != order["subtotal_cents"]
        ):
            raise ValueError("Состав заявки не совпадает с сохранённой суммой.")
    return result


# Вызов находится внутри общей транзакции импорта: ошибка отменяет и старые, и новые разделы.
def merge_commerce(db, data, mode):
    counts = {"added": 0, "updated": 0, "skipped": 0}
    # Группируем позиции один раз, чтобы большие файлы не сканировались заново для каждой заявки.
    lines_by_order = {}
    for line in data["order_lines"]:
        lines_by_order.setdefault(line["order_id"], []).append(line)
    for row in data["exchange_rates"]:
        old = db.execute(
            "SELECT * FROM exchange_rates WHERE code=?", (row["code"],)
        ).fetchone()
        if old is None or mode == "update":
            db.execute(
                "INSERT INTO exchange_rates(code,rub_per_unit,updated_at) VALUES (?,?,?) ON CONFLICT(code) DO UPDATE SET rub_per_unit=excluded.rub_per_unit,updated_at=excluded.updated_at",
                tuple(row[c] for c in COMMERCE_COLUMNS["exchange_rates"]),
            )
            counts["added" if old is None else "updated"] += 1
        else:
            counts["skipped"] += 1
    for row in data["orders"]:
        old = db.execute("SELECT * FROM orders WHERE id=?", (row["id"],)).fetchone()
        incoming_lines = sorted(
            lines_by_order.get(row["id"], []),
            key=lambda r: r["position"],
        )
        if old is not None:
            existing_lines = [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM order_lines WHERE order_id=? ORDER BY position",
                    (row["id"],),
                )
            ]
            if (
                any(
                    str(old[c]) != str(row[c])
                    for c in COMMERCE_COLUMNS["orders"]
                    if c != "status"
                )
                or existing_lines != incoming_lines
            ):
                raise ValueError(
                    "Заявка с таким ID уже есть с другим составом или реквизитами. Импорт отменён."
                )
            if mode == "update" and old["status"] != row["status"]:
                db.execute(
                    "UPDATE orders SET status=? WHERE id=?", (row["status"], row["id"])
                )
                counts["updated"] += 1
            else:
                counts["skipped"] += 1
            continue
        columns = COMMERCE_COLUMNS["orders"]
        db.execute(
            f"INSERT INTO orders({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
            [row[c] for c in columns],
        )
        columns = COMMERCE_COLUMNS["order_lines"]
        for line in incoming_lines:
            db.execute(
                f"INSERT INTO order_lines({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                [line[c] for c in columns],
            )
        counts["added"] += 1 + len(incoming_lines)
    return counts
