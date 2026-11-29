# Локальная форма заказа для MVP. Оплата, магазин и курьерские службы не подключены.
# Перед сохранением сервер заново проверяет состав, цены, курс и подписанную котировку.
# Снимок заказа самостоятельный: последующее изменение справочников его не переписывает.

from datetime import date, datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import json
import re
import sqlite3
from uuid import uuid4

from flask import abort, flash, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer

from commerce_data import (
    COMMERCE_COLUMNS,
    MAX_INTEGER,
    STATUSES,
    checked_phone,
    checked_text,
    subtotal_cents,
)
from currency import CURRENCIES, configured_rate, current_currency


# Стоимость доставки указывает сам пользователь, в выбранной валюте, включая нулевое значение.
def delivery_fee(raw):
    try:
        fee = Decimal(str(raw).replace(",", ".").strip())
    except InvalidOperation:
        raise ValueError("Стоимость доставки должна быть числом.")
    if (
        not fee.is_finite()
        or not 0 <= fee <= Decimal("1000000")
        or fee.as_tuple().exponent < -2
    ):
        raise ValueError(
            "Доставка: от 0 до 1 000 000, не более двух знаков после запятой."
        )
    return int(fee * 100)


# Служебные события хранятся в UTC, отображаются в действующем московском времени UTC+3.
def moscow_time(raw):
    return (
        datetime.fromisoformat(raw)
        .astimezone(timezone(timedelta(hours=3)))
        .strftime("%d.%m.%Y %H:%M МСК")
    )


# Суммы возвращаются в валюте зафиксированного заказа, а не текущего переключателя интерфейса.
def order_view(order, lines=None):
    result = dict(order)
    result["symbol"] = CURRENCIES[result["currency_code"]]["symbol"]
    result["status_label"] = STATUSES[result["status"]]
    for field in ("subtotal", "delivery", "total"):
        result[field] = Decimal(result[field + "_cents"]) / 100
    result["created_label"] = moscow_time(result["created_at"])
    if lines is not None:
        result["lines"] = []
        for line in lines:
            record = dict(line)
            record["price"] = (
                Decimal(record["unit_rub_cents"])
                / 100
                / Decimal(result["rub_per_unit"])
            )
            record["cost"] = Decimal(record["quantity"]) * record["price"]
            result["lines"].append(record)
    return result


# Зависимости передаются из app.py; модуль не создаёт вторую базу или сервер.
def register_delivery(app, db, calculate, parse_date):
    signer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="delivery-quote-v1")
    app.jinja_env.filters["moscow"] = moscow_time

    # Котировка содержит только серверные цены. Полная корзина обязательна для оформления.
    def quote_for(basket_id, store_id, on_date):
        basket = (
            db().execute("SELECT * FROM baskets WHERE id=?", (basket_id,)).fetchone()
        )
        if basket is None:
            raise ValueError("Выберите существующую корзину.")
        quotes = calculate(db(), basket_id, on_date)
        quote = next((q for q in quotes if q["id"] == store_id), None)
        if quote is None:
            raise ValueError("Выберите существующий магазин.")
        if not quote["complete"]:
            raise ValueError(
                "Оформление недоступно: корзина пуста или нет цен — "
                + ", ".join(quote["missing"])
            )
        code = current_currency()["code"]
        rate = configured_rate(db(), code)
        lines = [
            {
                "position": index,
                "product_name": line["name"],
                "unit": line["unit"],
                "quantity": line["quantity"],
                "unit_rub_cents": int(line["price"] * 100),
            }
            for index, line in enumerate(quote["lines"], 1)
        ]
        snapshot = {
            "basket_name": basket["name"],
            "store_name": quote["name"],
            "price_date": on_date,
            "currency_code": code,
            "rub_per_unit": str(rate),
            "lines": lines,
        }
        fingerprint = hashlib.sha256(
            json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return {
            **snapshot,
            "fingerprint": fingerprint,
            "subtotal_cents": subtotal_cents(lines, rate),
            "symbol": CURRENCIES[code]["symbol"],
        }

    # Одна страница объединяет выбор корзины/магазина, контакты, итог и историю локальных заявок.
    @app.route("/delivery", methods=["GET", "POST"])
    def delivery():
        errors = {}
        source = request.form if request.method == "POST" else request.args
        baskets = db().execute("SELECT * FROM baskets ORDER BY id").fetchall()
        stores = db().execute("SELECT * FROM stores ORDER BY id").fetchall()

        # Подменённый или пустой ID нельзя молча заменять первой корзиной/магазином.
        def selected_id(field, fallback):
            if field not in source and request.method == "GET":
                return fallback
            try:
                value = int(source.get(field, ""))
                if value <= 0:
                    raise ValueError
                return value
            except (ValueError, TypeError):
                errors["selection"] = "Выберите существующую корзину и магазин."
                return None

        basket_id = selected_id("basket", baskets[0]["id"] if baskets else None)
        latest = (
            db().execute("SELECT max(date) FROM prices").fetchone()[0]
            or date.today().isoformat()
        )
        try:
            on_date = parse_date(source.get("date", latest))
        except ValueError as error:
            errors["selection"] = str(error)
            on_date = latest
        quotes = calculate(db(), basket_id, on_date) if basket_id else []
        default = next((q["id"] for q in quotes if q["complete"]), None)
        store_id = selected_id("store", default)
        quote = None
        if basket_id and store_id:
            try:
                quote = quote_for(basket_id, store_id, on_date)
            except ValueError as error:
                errors["selection"] = str(error)
        elif baskets:
            errors["selection"] = (
                "Нужна непустая корзина с полными ценами хотя бы одного магазина на выбранную дату."
            )
        order_key = uuid4().hex
        fee = 0
        if request.method == "POST":
            try:
                token = signer.loads(request.form.get("quote_token", ""), max_age=900)
                if not hmac.compare_digest(
                    token["csrf"], session["csrf"]
                ) or not re.fullmatch(r"[0-9a-f]{32}", token["key"]):
                    raise ValueError("Откройте форму оформления заново.")
                order_key = token["key"]
                existing = (
                    db()
                    .execute("SELECT id FROM orders WHERE id=?", (order_key,))
                    .fetchone()
                )
                if existing:
                    return redirect(
                        url_for("order_detail", order_id=order_key), code=303
                    )
            except (BadSignature, ValueError, KeyError, TypeError):
                errors["form"] = (
                    "Подтверждение состава недействительно или устарело. Проверьте сумму и повторите сохранение."
                )
                token = None
            values = {}
            for field, label, maximum, minimum in [
                ("recipient", "Получатель", 100, 2),
                ("address", "Адрес", 500, 5),
                ("comment", "Комментарий", 1000, 0),
            ]:
                try:
                    values[field] = checked_text(
                        request.form.get(field, ""), label, maximum, minimum
                    )
                except ValueError as error:
                    errors[field] = str(error)
            try:
                values["phone"] = checked_phone(request.form.get("phone"))
            except ValueError as error:
                errors["phone"] = str(error)
            try:
                fee = delivery_fee(request.form.get("delivery_fee", "0"))
            except ValueError as error:
                errors["delivery_fee"] = str(error)
            desired = request.form.get("delivery_date", "")
            try:
                desired = parse_date(desired) if desired else None
                if desired and desired < date.today().isoformat():
                    raise ValueError("Желаемая дата доставки не может быть в прошлом.")
            except ValueError as error:
                errors["delivery_date"] = str(error)
            if not quote:
                errors.setdefault("selection", "Выберите доступную корзину и магазин.")
            if not errors:
                try:
                    # Повторная проверка и сохранение защищены одной транзакцией от параллельного изменения цен.
                    db().execute("BEGIN IMMEDIATE")
                    existing = (
                        db()
                        .execute("SELECT id FROM orders WHERE id=?", (order_key,))
                        .fetchone()
                    )
                    if existing:
                        db().rollback()
                        return redirect(
                            url_for("order_detail", order_id=order_key), code=303
                        )
                    quote = quote_for(basket_id, store_id, on_date)
                    if not hmac.compare_digest(
                        token["fingerprint"], quote["fingerprint"]
                    ):
                        raise ValueError(
                            "Состав, цены или курс изменились. Проверьте обновлённую сумму и сохраните заявку ещё раз."
                        )
                    total = quote["subtotal_cents"] + fee
                    if total > MAX_INTEGER:
                        raise ValueError("Итог заявки слишком велик.")
                    record = {
                        key: quote[key]
                        for key in (
                            "basket_name",
                            "store_name",
                            "price_date",
                            "currency_code",
                            "rub_per_unit",
                            "subtotal_cents",
                        )
                    }
                    record.update(
                        values,
                        id=order_key,
                        delivery_date=desired,
                        delivery_cents=fee,
                        total_cents=total,
                        created_at=datetime.now(timezone.utc).isoformat(
                            timespec="seconds"
                        ),
                        status="new",
                    )
                    columns = COMMERCE_COLUMNS["orders"]
                    db().execute(
                        f"INSERT INTO orders({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                        [record[c] for c in columns],
                    )
                    columns = COMMERCE_COLUMNS["order_lines"]
                    for line in quote["lines"]:
                        record_line = dict(line, order_id=order_key)
                        db().execute(
                            f"INSERT INTO order_lines({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                            [record_line[c] for c in columns],
                        )
                    db().commit()
                except ValueError as error:
                    db().rollback()
                    errors["form"] = str(error)
                except sqlite3.Error:
                    db().rollback()
                    app.logger.exception("Local delivery order could not be saved")
                    errors["form"] = (
                        "Заявка не сохранена из-за ошибки базы. Данные остались без изменений. Повторите попытку."
                    )
                else:
                    flash(
                        "Заявка сохранена локально. В магазин или курьерскую службу она не отправлялась.",
                        "success",
                    )
                    return redirect(
                        url_for("order_detail", order_id=order_key), code=303
                    )
        quote_token = (
            signer.dumps(
                {
                    "key": order_key,
                    "fingerprint": quote["fingerprint"],
                    "csrf": session["csrf"],
                }
            )
            if quote
            else ""
        )
        if quote:
            quote["subtotal"] = Decimal(quote["subtotal_cents"]) / 100
            quote["total"] = Decimal(quote["subtotal_cents"] + fee) / 100
            for line in quote["lines"]:
                line["price"] = (
                    Decimal(line["unit_rub_cents"])
                    / 100
                    / Decimal(quote["rub_per_unit"])
                )
                line["cost"] = Decimal(line["quantity"]) * line["price"]
        orders = [
            order_view(row)
            for row in db().execute(
                "SELECT * FROM orders ORDER BY created_at DESC,id DESC LIMIT 100"
            )
        ]
        return render_template(
            "delivery.html",
            baskets=baskets,
            stores=stores,
            selected_basket=basket_id,
            selected_store=store_id,
            on_date=on_date,
            quote=quote,
            quote_token=quote_token,
            orders=orders,
            errors=errors,
            today=date.today().isoformat(),
        ), 422 if errors else 200

    # Карточка использует только снимок: текущая валюта и текущие цены не меняют итог.
    @app.get("/orders/<order_id>")
    def order_detail(order_id):
        order = db().execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if order is None:
            abort(404)
        lines = (
            db()
            .execute(
                "SELECT * FROM order_lines WHERE order_id=? ORDER BY position",
                (order_id,),
            )
            .fetchall()
        )
        return render_template(
            "order_detail.html", order=order_view(order, lines), statuses=STATUSES
        )

    # Статусы меняет локальный оператор; это не подтверждение настоящей курьерской службы.
    @app.post("/orders/<order_id>/status")
    def order_status(order_id):
        if (
            db().execute("SELECT 1 FROM orders WHERE id=?", (order_id,)).fetchone()
            is None
        ):
            abort(404)
        status = request.form.get("status")
        if status not in STATUSES:
            abort(422, description="Выберите существующий статус заявки.")
        with db():
            db().execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
        flash("Статус локальной заявки обновлён.", "success")
        return redirect(url_for("order_detail", order_id=order_id), code=303)
