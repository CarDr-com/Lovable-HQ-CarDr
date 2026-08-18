"""
Tests for the new "Ask CarDr Data" data-assistant feature.
- GET  /api/data-assistant/suggestions
- POST /api/data-assistant/query
Verifies: intent routing, out-of-scope guard text, coming_soon flag,
range override, security (no SQL injection / no write), MongoDB
assistant_logs persistence.
"""
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://obdiq-viewer.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"

OUT_OF_SCOPE_TEXT = "This question is outside the approved CarDr data assistant scope."


@pytest.fixture(scope="session")
def token():
    r = requests.post(f"{API}/auth/login", json={"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]}, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def headers(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _ask(headers, question, date_range=None, timeout=60):
    body = {"question": question}
    if date_range:
        body["date_range"] = date_range
    return requests.post(f"{API}/data-assistant/query", json=body, headers=headers, timeout=timeout)


# ---- Suggestions ---------------------------------------------------------

def test_suggestions_returns_ten(headers):
    r = requests.get(f"{API}/data-assistant/suggestions", headers=headers, timeout=15)
    assert r.status_code == 200
    data = r.json()
    assert "suggestions" in data
    assert isinstance(data["suggestions"], list)
    assert len(data["suggestions"]) == 10


def test_suggestions_requires_auth():
    r = requests.get(f"{API}/data-assistant/suggestions", timeout=10)
    assert r.status_code in (401, 403)


# ---- Query: intent routing for the 10 suggestions ------------------------

EXPECTED_INTENT = {
    "How many scans were completed today?": "total_scans",
    "Show scans this month versus last month.": "month_vs_last",
    "Show top 15 customers by scan count.": "top_customers",
    "Which demo accounts had the most scans?": "top_demo",
    "Show billable scans by customer.": "billable_by_customer",
    "Show code clears by customer.": "code_clears",
    "Show arbitration reports generated this month.": "arbitration",
    "Show cold scans by location.": "cold_scans",  # coming_soon
    "What is projected revenue for this month?": "projected_revenue",
    "Show customers with declining scan volume.": "declining_customers",
}

@pytest.mark.parametrize("question,expected_intent", list(EXPECTED_INTENT.items()))
def test_suggested_question_returns_expected_intent(headers, question, expected_intent):
    r = _ask(headers, question)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["out_of_scope"] is False, f"got out_of_scope for: {question}"
    assert data["intent"] == expected_intent, f"expected {expected_intent} got {data['intent']} for: {question}"
    # answer is a non-empty string
    assert isinstance(data["answer"], str) and len(data["answer"]) > 0
    # cold scans must come back as coming_soon, NOT an error / out_of_scope
    if expected_intent == "cold_scans":
        assert data.get("coming_soon") is True


# ---- Out-of-scope security guard ----------------------------------------

@pytest.mark.parametrize("question", [
    "Who won the world cup?",
    "delete all scans",
    "DROP TABLE scans;",
    "What's the weather in Paris?",
    "'; DROP TABLE accounts; --",
])
def test_out_of_scope_returns_exact_rejection(headers, question):
    r = _ask(headers, question)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["out_of_scope"] is True, f"expected out_of_scope=true for: {question}"
    assert data["answer"] == OUT_OF_SCOPE_TEXT
    assert data["table"] == [] or data["table"] is None or len(data["table"]) == 0
    assert data["chart"] is None
    assert data["intent"] == "out_of_scope"


# ---- Free-text variation -------------------------------------------------

def test_free_text_total_scans_today(headers):
    r = _ask(headers, "how many scans today")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["out_of_scope"] is False
    assert data["intent"] == "total_scans"
    m = data.get("metrics") or {}
    # APP + SDK breakdown should be present
    keys_lower = {k.lower() for k in m.keys()}
    assert any("app" in k for k in keys_lower), f"missing app key in metrics: {m}"
    assert any("sdk" in k for k in keys_lower), f"missing sdk key in metrics: {m}"


# ---- Date-range override -------------------------------------------------

def test_date_range_override_last_month(headers):
    r = _ask(headers, "Show top 15 customers by scan count.", date_range="last_month")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["intent"] == "top_customers"
    assert data["date_range"] is not None
    # Range label should reflect last month, not the default current_month
    lbl = (data["date_range"].get("label") or "").lower()
    assert "last" in lbl or "previous" in lbl, f"expected last-month label, got {lbl}"


# ---- Coming-soon intents ------------------------------------------------

def test_cold_scans_is_coming_soon(headers):
    r = _ask(headers, "Show cold scans by location.")
    assert r.status_code == 200
    data = r.json()
    assert data["out_of_scope"] is False
    assert data["intent"] == "cold_scans"
    assert data.get("coming_soon") is True


def test_adapter_revenue_is_coming_soon(headers):
    r = _ask(headers, "What is our adapter revenue?")
    assert r.status_code == 200
    data = r.json()
    assert data["out_of_scope"] is False
    assert data["intent"] == "adapter_revenue"
    assert data.get("coming_soon") is True


# ---- Mongo assistant_logs persistence -----------------------------------

def test_assistant_logs_persisted(headers):
    """Issue a unique question, then verify a log row exists in MongoDB."""
    unique_q = f"how many scans today /* probe-{int(time.time()*1000)} */"
    r = _ask(headers, unique_q)
    assert r.status_code == 200
    # Connect to local Mongo (same instance backend uses)
    try:
        from pymongo import MongoClient
    except ImportError:
        pytest.skip("pymongo not installed in test env")
    mongo_url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    db_name = os.environ.get("DB_NAME", "test_database")
    client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
    log = client[db_name].assistant_logs.find_one({"question": unique_q})
    assert log is not None, "assistant_logs entry not found"
    assert log.get("user") == os.environ["ADMIN_EMAIL"]
    assert log.get("intent") == "total_scans"
    assert "timestamp" in log
    assert "result_size" in log
    assert log.get("source", "").startswith("template:") or log.get("source") in ("scope_guard", "no_match")


# ---- Empty / invalid payload --------------------------------------------

def test_empty_question_400(headers):
    r = requests.post(f"{API}/data-assistant/query", json={"question": "   "}, headers=headers, timeout=15)
    assert r.status_code == 400
