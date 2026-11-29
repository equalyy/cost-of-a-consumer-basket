# Проверки валют, локальных заявок и переноса расширенных данных.
# Все базы временные; проверки не отправляют заказы и не обращаются к курсам в интернете.

import io
import json
import re
import sqlite3

import pytest
from itsdangerous import SignatureExpired, URLSafeTimedSerializer

import app as app_module
from app import create_app
from data_transfer import encode_file, sample_data
from delivery import moscow_time


# Одна исходная корзина из ТЗ: 2 кг по 80 + 1 л по 100 = 260 RUB.
@pytest.fixture
def application(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "commerce-tests-only",
            "DATABASE": str(tmp_path / "commerce.sqlite3"),
        }
    )
    client = app.test_client()
    response = client.post(
        "/transfer",
        data={
            "csrf": csrf(client),
            "file": (io.BytesIO(encode_file(sample_data(), "json")), "sample.json"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    return app


# Токен читается из сессии, как при обычной отправке формы браузером.
def csrf(client):
    client.get("/")
    with client.session_transaction() as state:
        return state["csrf"]


# Общая отправка сохраняет серверную CSRF-защиту во всех сценариях.
def post(client, path, data):
    return client.post(path, data={**data, "csrf": csrf(client)})


# Ручной курс теста: 100 рублей за USD, 125 за EUR. Официальными эти значения не являются.
def dollar(client):
    assert post(client, "/currencies", {"USD": "100", "EUR": "125"}).status_code == 302
    assert (
        post(client, "/currency", {"currency": "USD", "next": "/delivery"}).status_code
        == 303
    )


# Сохранённый снимок читается непосредственно из SQLite для проверки финансовой точности.
def records(application, table):
    with sqlite3.connect(application.config["DATABASE"]) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(f"SELECT * FROM {table}")]


# Валидная форма включает выданную сервером котировку, а не доверенную клиентскую сумму.
def order_form(client):
    response = client.get("/delivery?basket=1&store=1&date=2026-01-01")
    assert response.status_code == 200
    token = re.search(
        r'name="quote_token" value="([^"]+)"', response.get_data(as_text=True)
    ).group(1)
    return {
        "basket": "1",
        "store": "1",
        "date": "2026-01-01",
        "quote_token": token,
        "recipient": "Тестовый получатель",
        "phone": "+7 (999) 000-00-00",
        "address": "Примерск, Примерная улица, дом 1",
        "delivery_date": "",
        "comment": "Вымышленные данные",
        "delivery_fee": "1.25",
    }


# Создание возвращает ссылку на неизменяемую карточку заявки.
def place_order(client):
    form = order_form(client)
    response = post(client, "/delivery", form)
    assert response.status_code == 303, response.get_data(as_text=True)
    return response.headers["Location"], form


# Символ, таблицы и данные графиков действительно конвертируются; проценты не меняют размерность.
def test_currency_display_price_entry_and_base_storage(application):
    client = application.test_client()
    assert post(client, "/currency", {"currency": "USD"}).status_code == 303
    with client.session_transaction() as state:
        assert state.get("currency", "RUB") == "RUB"
    dollar(client)
    page = client.get("/?basket=1&start=2026-01-01&date=2026-01-01").get_data(
        as_text=True
    )
    assert "2,60" in page and "$" in page
    chart = json.loads(
        re.search(
            r'<script id="chart-data" type="application/json">(.*?)</script>',
            page,
            re.S,
        ).group(1)
    )
    assert chart["currency"] == "USD" and chart["values"] == [2.6]
    assert (
        post(
            client,
            "/prices",
            {
                "action": "price",
                "store_id": "1",
                "product_id": "1",
                "date": "2026-02-01",
                "price": "2.25",
                "price_currency": "USD",
            },
        ).status_code
        == 302
    )
    assert records(application, "prices")[-1]["cents"] == 22500
    post(client, "/currencies", {"USD": "80", "EUR": "125"})
    assert records(application, "prices")[-1]["cents"] == 22500
    exported = client.get("/transfer/export/json").json
    assert exported["version"] == 2 and exported["prices"][-1]["price"] == "225.00"


# Неверный курс не допускает частичного сохранения; все изменяющие действия требуют CSRF.
@pytest.mark.parametrize(
    "invalid", ["0", "-1", "NaN", "Infinity", "0.0000001", "1000001", "abc"]
)
def test_bad_rates_are_atomic(application, invalid):
    client = application.test_client()
    response = post(client, "/currencies", {"USD": "90", "EUR": invalid})
    assert response.status_code == 422
    assert records(application, "exchange_rates") == []
    assert (
        client.post("/currencies", data={"USD": "90", "EUR": "100"}).status_code == 400
    )


# Переключение валюты не должно отправлять браузер на посторонний сайт.
@pytest.mark.parametrize(
    "target",
    [
        "https://example.com/",
        "//example.com/",
        "/\\example.com/",
        "http://[",
        "\n//example.com",
    ],
)
def test_currency_redirect_stays_local(application, target):
    response = post(
        application.test_client(), "/currency", {"currency": "RUB", "next": target}
    )
    assert response.status_code == 303 and response.headers["Location"] == "/"


# При повторной отправке той же формы создаётся ровно одна заявка с тем же снимком.
def test_order_snapshot_currency_idempotency_and_history(application):
    client = application.test_client()
    dollar(client)
    location, form = place_order(client)
    order = records(application, "orders")[0]
    assert order["currency_code"] == "USD" and order["rub_per_unit"] == "100"
    assert (order["subtotal_cents"], order["delivery_cents"], order["total_cents"]) == (
        260,
        125,
        385,
    )
    assert len(records(application, "order_lines")) == 2
    assert post(client, "/delivery", form).headers["Location"] == location
    assert len(records(application, "orders")) == 1
    post(client, "/currencies", {"USD": "200", "EUR": "125"})
    post(client, "/currency", {"currency": "EUR"})
    post(
        client,
        "/prices",
        {
            "action": "price",
            "store_id": "1",
            "product_id": "1",
            "date": "2026-01-01",
            "price": "999",
        },
    )
    post(client, "/baskets", {"action": "delete", "basket_id": "1"})
    detail = client.get(location).get_data(as_text=True)
    assert "3,85 $" in detail and "Тестовый получатель" in detail
    assert records(application, "orders")[0] == order
    assert (
        post(client, location + "/status", {"status": "completed"}).status_code == 303
    )
    assert records(application, "orders")[0]["status"] == "completed"
    assert post(client, location + "/status", {"status": "unknown"}).status_code == 422


# После изменения цен, количества или курса старая котировка не должна молча сохраняться.
@pytest.mark.parametrize("change", ["price", "quantity", "rate"])
def test_stale_order_quote_requires_review(application, change):
    client = application.test_client()
    dollar(client)
    form = order_form(client)
    with sqlite3.connect(application.config["DATABASE"]) as db:
        if change == "price":
            db.execute("UPDATE prices SET cents=9000 WHERE id=1")
        elif change == "quantity":
            db.execute("UPDATE items SET quantity='3' WHERE id=1")
        else:
            db.execute("UPDATE exchange_rates SET rub_per_unit='110' WHERE code='USD'")
    response = post(client, "/delivery", form)
    assert response.status_code == 422 and "изменились" in response.get_data(
        as_text=True
    )
    assert records(application, "orders") == []


# Сервер проверяет контакты, дату и стоимость, даже если клиент обошёл HTML-ограничения.
@pytest.mark.parametrize(
    "change",
    [
        {"recipient": ""},
        {"phone": "abc"},
        {"address": "x"},
        {"delivery_fee": "-1"},
        {"delivery_fee": "NaN"},
        {"delivery_fee": "1.001"},
        {"delivery_date": "2000-01-01"},
        {"quote_token": "wrong"},
        {"basket": "wrong"},
        {"basket": "0"},
        {"store": ""},
        {"store": "-1"},
        {"store": "999"},
    ],
)
def test_invalid_orders_keep_database(application, change):
    client = application.test_client()
    form = {**order_form(client), **change}
    assert post(client, "/delivery", form).status_code == 422
    assert records(application, "orders") == []


# Просроченный подписанный снимок обновляется через понятную ошибку формы.
def test_expired_quote_and_incomplete_store(application, monkeypatch):
    client = application.test_client()
    form = order_form(client)
    original = URLSafeTimedSerializer.loads

    # Просрочиваем только котировку; подписанная браузерная сессия остаётся рабочей.
    def expired(self, *args, **kwargs):
        if kwargs.get("max_age") == 900:
            raise SignatureExpired("test expiration")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(URLSafeTimedSerializer, "loads", expired)
    assert post(client, "/delivery", form).status_code == 422
    assert records(application, "orders") == []
    monkeypatch.setattr(URLSafeTimedSerializer, "loads", original)
    with sqlite3.connect(application.config["DATABASE"]) as db:
        db.execute("DELETE FROM prices WHERE product_id=2")
    response = post(client, "/delivery", form)
    assert response.status_code == 422 and "нет цен" in response.get_data(as_text=True)


# Ошибка записи одной позиции должна откатить также уже созданную шапку заказа.
def test_order_database_error_rolls_back_every_line(application):
    client = application.test_client()
    form = order_form(client)
    with sqlite3.connect(application.config["DATABASE"]) as db:
        db.execute(
            "CREATE TRIGGER fail_order_line BEFORE INSERT ON order_lines "
            "WHEN NEW.position=2 BEGIN SELECT RAISE(ABORT, 'test failure'); END"
        )
    response = post(client, "/delivery", form)
    assert response.status_code == 422
    assert "ошибки базы" in response.get_data(as_text=True)
    assert records(application, "orders") == []
    assert records(application, "order_lines") == []


# Все три формата переносят и снимок, и ручные курсы; повтор не создаёт новых заявок.
@pytest.mark.parametrize("extension", ["json", "csv", "xlsx"])
def test_commerce_roundtrip_all_formats(application, tmp_path, extension):
    client = application.test_client()
    dollar(client)
    location, _ = place_order(client)
    exported = client.get("/transfer/export/" + extension).data
    other = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "other",
            "DATABASE": str(tmp_path / f"other-{extension}.sqlite3"),
        }
    )
    other_client = other.test_client()
    for _ in range(2):
        response = other_client.post(
            "/transfer",
            data={
                "csrf": csrf(other_client),
                "mode": "keep",
                "file": (io.BytesIO(exported), "backup." + extension),
            },
            content_type="multipart/form-data",
        )
        assert response.status_code == 302, response.get_data(as_text=True)
    assert records(other, "orders") == records(application, "orders")
    assert records(other, "order_lines") == records(application, "order_lines")
    assert records(other, "exchange_rates") == records(application, "exchange_rates")
    assert "3,85 $" in other_client.get(location).get_data(as_text=True)


# Ошибка снимка откатывает импорт целиком, включая справочники и изменение курсов.
def test_commerce_conflict_rolls_back_core_and_rates(application):
    client = application.test_client()
    dollar(client)
    place_order(client)
    data = client.get("/transfer/export/json").json
    data["stores"].append({"id": 2, "name": "Не должен сохраниться"})
    data["exchange_rates"][0]["rub_per_unit"] = "222"
    data["orders"][0]["address"] = "Другой адрес с тем же ID"
    response = client.post(
        "/transfer",
        data={
            "csrf": csrf(client),
            "mode": "update",
            "file": (io.BytesIO(json.dumps(data).encode()), "conflict.json"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 422
    assert len(records(application, "stores")) == 1
    assert records(application, "exchange_rates")[0]["rub_per_unit"] == "100"


# Повреждённые суммы, связи и даты в файле не должны попадать в журнал или менять справочники.
@pytest.mark.parametrize(
    "table,field,value",
    [
        ("orders", "total_cents", 1),
        ("orders", "subtotal_cents", -1),
        ("orders", "created_at", "2026-01-01T12:00:00"),
        ("orders", "created_at", "9999-12-31T23:59:59+00:00"),
        ("order_lines", "quantity", "0"),
        ("order_lines", "order_id", "f" * 32),
    ],
)
def test_invalid_order_import_preserves_database(application, table, field, value):
    client = application.test_client()
    place_order(client)
    data = client.get("/transfer/export/json").json
    before = client.get("/transfer/export/json").data
    data[table][0][field] = value
    data["stores"].append({"id": 2, "name": "Не должен сохраниться"})
    response = client.post(
        "/transfer",
        data={
            "csrf": csrf(client),
            "file": (io.BytesIO(encode_file(data, "json")), "invalid.json"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 422
    assert client.get("/transfer/export/json").data == before


# Полная очистка включает новые таблицы; резервная копия восстанавливает всё после неё.
def test_full_reset_removes_commerce_and_backup_restores(application, monkeypatch):
    client = application.test_client()
    dollar(client)
    place_order(client)
    backup = client.get("/transfer/export/json").data
    clock = [1000]
    monkeypatch.setattr(app_module, "time", lambda: clock[0])
    confirmation = post(client, "/data/reset/prepare", {}).json["confirmation"]
    clock[0] += 3
    assert (
        post(client, "/data/reset", {"confirmation": confirmation}).status_code == 303
    )
    for table in (
        "orders",
        "order_lines",
        "exchange_rates",
        "prices",
        "products",
        "stores",
        "baskets",
        "items",
        "metadata",
    ):
        assert records(application, table) == []
    response = client.post(
        "/transfer",
        data={"csrf": csrf(client), "file": (io.BytesIO(backup), "restored.json")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    assert len(records(application, "orders")) == 1
    assert moscow_time("2026-11-29T23:45:00+00:00") == "30.11.2026 02:45 МСК"
