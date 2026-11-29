# Валюты MVP: базовые цены хранятся в рублях, отображение пересчитывается через Decimal.
# Курсы вводятся вручную как количество рублей за 1 USD/EUR; сетевых запросов нет.
# Выбор валюты относится к браузеру, курсы сохраняются в SQLite и входят в экспорт.

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urlsplit

from flask import flash, g, redirect, render_template, request, session, url_for

CURRENCIES = {
    "RUB": {"symbol": "₽", "name": "Российский рубль"},
    "USD": {"symbol": "$", "name": "Доллар США"},
    "EUR": {"symbol": "€", "name": "Евро"},
}
CENT = Decimal("0.01")


# Единые ограничения для ручного ввода и переносимых файлов.
def parse_rate(raw):
    try:
        value = Decimal(str(raw).strip().replace(",", "."))
    except InvalidOperation:
        raise ValueError("Курс должен быть числом.")
    if not value.is_finite() or not Decimal("0.000001") <= value <= Decimal("1000000"):
        raise ValueError("Курс должен быть от 0,000001 до 1 000 000 рублей.")
    if value.as_tuple().exponent < -6:
        raise ValueError("У курса допускается не более 6 знаков после запятой.")
    return Decimal(format(value.normalize(), "f"))


# RUB всегда доступен; иностранная валюта требует сохранённого положительного курса.
def configured_rate(db, code):
    if code not in CURRENCIES:
        raise ValueError("Выберите RUB, USD или EUR.")
    if code == "RUB":
        return Decimal(1)
    row = db.execute(
        "SELECT rub_per_unit FROM exchange_rates WHERE code=?", (code,)
    ).fetchone()
    if row is None:
        raise ValueError(
            f"Сначала задайте ручной курс {code} в разделе «Валюты и курсы»."
        )
    return parse_rate(row[0])


# Данные текущего запроса кешируются в g; исторические заказы используют собственный курс.
def current_currency():
    return getattr(
        g, "display_currency", {"code": "RUB", "symbol": "₽", "rate": Decimal(1)}
    )


# Пересчёт всей суммы до округления: знак валюты сам по себе не заменяет конвертацию.
def converted(value, rate=None):
    if value is None:
        return None
    return (Decimal(value) / (rate or current_currency()["rate"])).quantize(
        CENT, rounding=ROUND_HALF_UP
    )


# Валюта графика совпадает с валютой таблиц; float используется только для визуализации.
def chart_amount(value):
    result = converted(value)
    return float(result) if result is not None else None


# Возврат после смены валюты разрешён только на локальные адреса приложения.
def safe_next(value):
    value = value or "/"
    try:
        parts = urlsplit(value)
    except ValueError:
        return "/"
    if (
        parts.scheme
        or parts.netloc
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or any(ord(c) < 32 for c in value)
    ):
        return "/"
    return value


# Подключает настройки, переключение, контекст шаблонов и денежные фильтры к фабрике Flask.
def register_currency(app, db, money):
    # Выбор применяется до рендеринга, поэтому все денежные элементы запроса согласованы.
    @app.before_request
    def choose_currency():
        code = session.get("currency", "RUB")
        try:
            rate = configured_rate(db(), code)
        except ValueError:
            code, rate = "RUB", Decimal(1)
            session["currency"] = code
        g.display_currency = {
            "code": code,
            "symbol": CURRENCIES[code]["symbol"],
            "rate": rate,
        }

    # Денежные фильтры получают рубли; проценты остаются в старом фильтре signed.
    app.jinja_env.filters["money"] = lambda value: money(converted(value))
    app.jinja_env.filters["cents"] = lambda value: money(
        converted(Decimal(value) / 100)
    )
    app.jinja_env.filters["amount_signed"] = lambda value: (
        "+" if value > 0 else ""
    ) + money(converted(value))
    app.jinja_env.filters["plain_money"] = money
    app.jinja_env.filters["rate"] = lambda value: format(
        Decimal(value).normalize(), "f"
    ).replace(".", ",")

    # Шаблоны получают только настроенные варианты; неподготовленные валюты отключены.
    @app.context_processor
    def currency_context():
        available = []
        for code, description in CURRENCIES.items():
            try:
                rate = configured_rate(db(), code)
            except ValueError:
                rate = None
            available.append(dict(description, code=code, rate=rate))
        return {"currency": current_currency(), "available_currencies": available}

    # Переключение сохраняет предпочтение в подписанной сессии этого браузера.
    @app.post("/currency")
    def select_currency():
        code = request.form.get("currency", "RUB")
        try:
            configured_rate(db(), code)
        except ValueError as error:
            flash(str(error), "error")
        else:
            session["currency"] = code
            session.permanent = True
        return redirect(safe_next(request.form.get("next")), code=303)

    # Оба ручных курса проверяются до записи; ошибка не оставляет частичное изменение.
    @app.route("/currencies", methods=["GET", "POST"])
    def currencies():
        errors = {}
        if request.method == "POST":
            values = {}
            for code in ("USD", "EUR"):
                raw = request.form.get(code, "").strip()
                try:
                    values[code] = parse_rate(raw) if raw else None
                except ValueError as error:
                    errors[code] = str(error)
            if not errors:
                with db():
                    for code, rate in values.items():
                        if rate is None:
                            db().execute(
                                "DELETE FROM exchange_rates WHERE code=?", (code,)
                            )
                        else:
                            db().execute(
                                "INSERT INTO exchange_rates(code,rub_per_unit,updated_at) VALUES (?,?,?) ON CONFLICT(code) DO UPDATE SET rub_per_unit=excluded.rub_per_unit,updated_at=excluded.updated_at",
                                (
                                    code,
                                    str(rate),
                                    datetime.now(timezone.utc).isoformat(
                                        timespec="seconds"
                                    ),
                                ),
                            )
                flash(
                    "Ручные курсы сохранены. Выберите валюту в верхней панели.",
                    "success",
                )
                return redirect(url_for("currencies"))
        rates = {
            row["code"]: dict(row)
            for row in db().execute("SELECT * FROM exchange_rates")
        }
        return render_template(
            "currencies.html", rates=rates, errors=errors
        ), 422 if errors else 200
