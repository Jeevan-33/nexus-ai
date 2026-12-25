"""Training and predicting through the API, on synthetic shop data."""

import csv
import io
from datetime import date, timedelta

import pytest
from conftest import MakeClient
from helpers import Account, run_as, sign_up, upload
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError

from app import synthetic

SHOP = synthetic.generate()
LAST_DAY = date(2026, 4, 30)


def as_csv(rows: list[dict], columns: list[str]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def load_shop(account: Account) -> None:
    sales = as_csv(SHOP.sales, synthetic.SALES_COLUMNS)
    stock = as_csv(SHOP.inventory, synthetic.INVENTORY_COLUMNS)
    assert upload(account, "sales", sales).status_code == 201
    assert upload(account, "inventory", stock).status_code == 201


def train(account: Account, task: str):
    return account.call("POST", "/ml/models", json={"task": task})


def get(account: Account, path: str, **params) -> dict:
    response = account.call("GET", f"/ml{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


PREDICTIONS = ["/forecasts/sales", "/forecasts/demand", "/inventory-risk", "/anomalies"]


@pytest.fixture
def shop(admin_a: Account) -> Account:
    load_shop(admin_a)
    for task in ("sales", "demand", "anomaly"):
        response = train(admin_a, task)
        assert response.status_code == 201, response.text
    return admin_a


def test_training_records_the_experiment(shop: Account) -> None:
    models = get(shop, "/models")
    assert sorted(m["task"] for m in models) == ["anomaly", "demand", "sales"]

    sales = next(m for m in models if m["task"] == "sales")
    detail = get(shop, f"/models/{sales['id']}")

    assert (detail["version"], detail["data_to"]) == (1, LAST_DAY.isoformat())
    assert len(detail["metrics"]["candidates"]) == 6
    assert detail["metrics"]["chosen"] == detail["algorithm"]
    assert detail["metrics"]["periods"]["test_from"] == "2026-04-17"
    assert detail["library_versions"]["scikit-learn"]
    assert "artifact" not in detail


def test_sales_forecast(shop: Account) -> None:
    body = get(shop, "/forecasts/sales", horizon=7)

    assert [p["date"] for p in body["points"]] == [
        (LAST_DAY + timedelta(days=n)).isoformat() for n in range(1, 8)
    ]
    assert body["total"] == pytest.approx(sum(p["value"] for p in body["points"]), abs=0.05)
    assert all(p["value"] > 0 for p in body["points"])
    assert body["model"]["data_changed"] is False
    assert body["model"]["test"]["mae"] > 0 and body["model"]["baseline_test"]["mae"] > 0
    assert body["warnings"] == []
    assert "measured for 14 days" in get(shop, "/forecasts/sales", horizon=28)["warnings"][0]


def test_demand_forecast(shop: Account) -> None:
    body = get(shop, "/forecasts/demand", limit=2, offset=1)

    assert body["products_available"] == 25
    assert [p["sku"] for p in body["products"]] == ["BEV-002", "BEV-003"]
    one = get(shop, "/forecasts/demand", sku="DAI-001", horizon=3)["products"]
    assert [p["sku"] for p in one] == ["DAI-001"] and len(one[0]["points"]) == 3
    assert shop.call("GET", "/ml/forecasts/demand?sku=NOPE").status_code == 404


def test_inventory_risk(shop: Account) -> None:
    body = get(shop, "/inventory-risk", lead_time_days=7, limit=100)
    items = body["items"]

    assert body["products_assessed"] == 25 and body["not_assessed"] == []
    chances = [i["stockout_probability"] for i in items]
    assert chances == sorted(chances, reverse=True)
    for item in items:
        if item["quantity_on_hand"] == 0:
            assert item["level"] == "high" and item["days_until_stockout"] == 0
        needed = item["demand_over_lead_time"] + item["safety_stock"] - item["quantity_on_hand"]
        assert item["suggested_order"] == pytest.approx(max(0, needed), abs=1)
    high = get(shop, "/inventory-risk", level="high")["items"]
    assert high and {i["level"] for i in high} == {"high"}


def test_anomalies(shop: Account) -> None:
    body = get(shop, "/anomalies", days=30, limit=100)

    assert (body["date_from"], body["date_to"]) == ("2026-04-01", LAST_DAY.isoformat())
    assert body["total_found"] >= len(body["items"])
    for item in body["items"]:
        assert body["date_from"] <= item["date"] <= body["date_to"]
        assert (item["sku"] is None) == (item["series"] == "revenue")


def test_saved_models_survive_a_restart(shop: Account, make_client: MakeClient) -> None:
    before = get(shop, "/forecasts/demand")

    restarted = make_client(environment="development")
    again = Account(restarted, shop.email, shop.password, shop.user_id, shop.organization_id)

    assert get(again.login(), "/forecasts/demand") == before


def test_new_data_is_reported_and_retraining_makes_a_new_version(shop: Account) -> None:
    extra = b"date,sku,qty,price\n2026-05-01,DAI-001,40,68\n"
    assert upload(shop, "sales", extra).status_code == 201

    body = get(shop, "/forecasts/sales")
    assert body["model"]["data_changed"] is True and body["history_to"] == "2026-05-01"

    assert train(shop, "sales").json()["version"] == 2
    assert get(shop, "/forecasts/sales")["model"]["data_changed"] is False


def test_only_the_newest_saved_models_are_kept(shop: Account, superuser: Engine) -> None:
    for _ in range(5):
        assert train(shop, "sales").status_code == 201

    with superuser.connect() as connection:
        kept = connection.execute(
            text(
                "SELECT version, artifact IS NOT NULL FROM ml_models "
                "WHERE task = 'sales' ORDER BY version"
            )
        ).all()
        audited = connection.scalar(
            text("SELECT count(*) FROM audit_logs WHERE action = 'model.trained'")
        )
    assert [tuple(row) for row in kept] == [(1, False)] + [(v, True) for v in range(2, 7)]
    assert audited == 8


def test_nothing_is_predicted_before_training(admin_a: Account) -> None:
    load_shop(admin_a)

    for path in PREDICTIONS:
        response = admin_a.call("GET", f"/ml{path}")
        assert response.status_code == 404, path
        assert "No model has been trained" in response.json()["error"]["message"]


@pytest.mark.parametrize("task", ["sales", "demand", "anomaly"])
def test_no_data_and_too_little_data_are_explained(admin_a: Account, task) -> None:
    empty = train(admin_a, task)
    upload(admin_a, "sales", b"date,sku,qty,price\n2026-05-01,A,1,5\n2026-05-02,A,2,5\n")
    short = train(admin_a, task)

    for response in (empty, short):
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "insufficient_data"
    assert admin_a.call("GET", "/ml/models").json() == []


def test_roles(shop: Account, admin_a: Account) -> None:
    viewer, analyst = admin_a.add("viewer"), admin_a.add("analyst")

    assert train(viewer, "sales").status_code == 403
    assert train(analyst, "sales").status_code == 201
    for path in [*PREDICTIONS, "/models"]:
        assert viewer.call("GET", f"/ml{path}").status_code == 200, path
        assert shop.client.get(f"/api/v1/ml{path}").status_code == 401, path


def test_organizations_cannot_reach_each_others_models(shop: Account, admin_b: Account) -> None:
    model = get(shop, "/models")[0]

    assert admin_b.call("GET", "/ml/models").json() == []
    assert admin_b.call("GET", f"/ml/models/{model['id']}").status_code == 404
    for path in PREDICTIONS:
        assert admin_b.call("GET", f"/ml{path}").status_code == 404, path


def test_the_database_itself_isolates_models(shop: Account, app_role: Engine) -> None:
    other = sign_up(shop.client, "Other").organization_id

    assert len(run_as(app_role, shop.organization_id, "SELECT id FROM ml_models")) == 3
    assert run_as(app_role, other, "SELECT id FROM ml_models") == []
    assert run_as(app_role, None, "SELECT id FROM ml_models") == []
    assert run_as(app_role, other, "UPDATE ml_models SET artifact = NULL") == 0
    for statement in ("DELETE FROM ml_models", "UPDATE ml_models SET metrics = '{}'"):
        with pytest.raises(ProgrammingError, match="permission denied"):
            run_as(app_role, shop.organization_id, statement)


def test_a_damaged_saved_model_is_refused(shop: Account, superuser: Engine) -> None:
    with superuser.begin() as connection:
        connection.execute(text("UPDATE ml_models SET artifact = 'junk' WHERE task = 'sales'"))

    response = shop.call("GET", "/ml/forecasts/sales")

    assert response.status_code == 409
    assert "damaged" in response.json()["error"]["message"]


@pytest.mark.parametrize(
    "body",
    [{}, {"task": "weather"}, {"task": "sales", "organization_id": "x"}, {"task": None}, []],
)
def test_bad_training_requests(admin_a: Account, body) -> None:
    assert admin_a.call("POST", "/ml/models", json=body).status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        "/forecasts/sales?horizon=0",
        "/forecasts/sales?horizon=29",
        "/forecasts/demand?limit=1000",
        "/inventory-risk?lead_time_days=0",
        "/inventory-risk?level=extreme",
        "/anomalies?days=abc",
        "/models/not-an-id",
        "/models?task=weather",
    ],
)
def test_bad_prediction_requests(admin_a: Account, path) -> None:
    assert admin_a.call("GET", f"/ml{path}").status_code == 422


def test_training_is_rate_limited(make_client: MakeClient) -> None:
    account = sign_up(make_client(environment="development", trainings_per_hour=1), "Limited")
    load_shop(account)

    assert train(account, "sales").status_code == 201
    response = train(account, "sales")
    assert response.status_code == 429 and response.headers["retry-after"] == "3600"


def test_only_one_training_at_a_time(admin_a: Account) -> None:
    slots = admin_a.client.app.state.database.training_slots
    assert slots.acquire(blocking=False)
    try:
        assert train(admin_a, "sales").status_code == 429
    finally:
        slots.release()
