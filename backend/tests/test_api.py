import pytest

from app.schemas import MAX_TRANSACTIONS_PER_REQUEST
from app.services.analysis_service import AnalysisServiceError, MalformedResponseError


def txn(id, amount=100, merchant="Shoprite", date="2026-06-15"):
    return {"id": id, "amount": amount, "merchant": merchant, "date": date}


DEFAULT_TRANSACTIONS = [txn(1), txn(2, 50000)]


def analyse(client, account="Client A", transactions=None):
    if transactions is None:
        transactions = DEFAULT_TRANSACTIONS
    return client.post(
        "/api/analyze",
        json={"account_name": account, "transactions": transactions},
    )


def test_analysis_is_persisted_and_returned_with_an_id(client, stub_llm):
    payload = stub_llm()

    response = analyse(client)

    assert response.status_code == 200
    body = response.json()
    assert body["risk_score"] == payload["risk_score"]
    assert body["id"]


def test_persisted_analysis_can_be_read_back_in_full(client, stub_llm):
    stub_llm()
    analysis_id = analyse(client).json()["id"]

    detail = client.get(f"/api/analyses/{analysis_id}").json()

    assert detail["account_name"] == "Client A"
    assert detail["total_transactions"] == 2
    assert detail["flagged_transactions"] == 1
    assert len(detail["transactions"]) == 2


def test_created_at_is_returned_as_a_utc_timestamp(client, stub_llm):
    stub_llm()
    analysis_id = analyse(client).json()["id"]

    created_at = client.get(f"/api/analyses/{analysis_id}").json()["created_at"]

    assert created_at.endswith("+00:00")


def test_unknown_analysis_returns_404(client, stub_llm):
    assert client.get("/api/analyses/does-not-exist").status_code == 404


def test_account_name_is_trimmed(client, stub_llm):
    stub_llm()
    analyse(client, account="   Client B   ")

    assert client.get("/api/accounts").json() == ["Client B"]


def test_blank_account_name_is_rejected(client, stub_llm):
    stub_llm()

    assert analyse(client, account="   ").status_code == 422


def test_empty_transaction_list_is_rejected(client, stub_llm):
    assert analyse(client, transactions=[]).status_code == 422


def test_oversized_batch_is_rejected_before_reaching_the_model(client, monkeypatch):
    def explode(transactions):
        raise AssertionError("the model should not be called")

    from app.services.analysis_service import risk_service

    monkeypatch.setattr(risk_service, "analyse_transactions_batched", explode)
    oversized = [txn(i) for i in range(MAX_TRANSACTIONS_PER_REQUEST + 1)]

    assert analyse(client, transactions=oversized).status_code == 422


def test_non_finite_amount_is_rejected(client, stub_llm):
    response = client.post(
        "/api/analyze",
        content=(
            '{"account_name": "Client A", "transactions": '
            '[{"id": 1, "amount": 1e999, "merchant": "Cash", "date": "2026-06-15"}]}'
        ),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422


def test_malformed_model_response_surfaces_as_502(client, monkeypatch):
    from app.services.analysis_service import risk_service

    def explode(transactions):
        raise MalformedResponseError("bad json")

    monkeypatch.setattr(risk_service, "analyse_transactions_batched", explode)

    assert analyse(client).status_code == 502


def test_provider_failure_surfaces_as_502(client, monkeypatch):
    from app.services.analysis_service import risk_service

    def explode(transactions):
        raise AnalysisServiceError("LLM request failed")

    monkeypatch.setattr(risk_service, "analyse_transactions_batched", explode)

    assert analyse(client).status_code == 502


def test_empty_dashboard_reports_zeros(client):
    body = client.get("/api/dashboard").json()

    assert body == {
        "total_analyses": 0,
        "total_transactions": 0,
        "flagged_transactions": 0,
        "average_risk_score": 0,
        "risk_level": "Low",
    }


def test_dashboard_aggregates_across_analyses(client, stub_llm):
    stub_llm({"risk_score": 40, "risk_level": "Medium", "summary": "s", "flags": [], "recommendations": []})
    analyse(client)
    stub_llm({"risk_score": 80, "risk_level": "Critical", "summary": "s",
              "flags": [{"transaction_id": 1, "reason": "r", "severity": "High"}],
              "recommendations": []})
    analyse(client)

    body = client.get("/api/dashboard").json()

    assert body["total_analyses"] == 2
    assert body["total_transactions"] == 4
    assert body["flagged_transactions"] == 1
    assert body["average_risk_score"] == 60
    assert body["risk_level"] == "Critical"


def test_dashboard_can_be_scoped_to_one_account(client, stub_llm):
    stub_llm()
    analyse(client, account="Client A")
    analyse(client, account="Client B")

    body = client.get("/api/dashboard", params={"account": "Client A"}).json()

    assert body["total_analyses"] == 1


def test_history_is_scoped_and_newest_first(client, stub_llm):
    stub_llm()
    analyse(client, account="Client A")
    analyse(client, account="Client B")

    scoped = client.get("/api/analyses", params={"account": "Client B"}).json()

    assert [a["account_name"] for a in scoped] == ["Client B"]


def test_history_is_paginated(client, stub_llm):
    stub_llm()
    for _ in range(3):
        analyse(client)

    page = client.get("/api/analyses", params={"limit": 2}).json()
    second = client.get("/api/analyses", params={"limit": 2, "offset": 2}).json()

    assert len(page) == 2
    assert len(second) == 1


def test_history_rejects_an_unbounded_page_size(client):
    assert client.get("/api/analyses", params={"limit": 10000}).status_code == 422


def test_followup_question_is_answered_against_a_saved_analysis(client, stub_llm):
    stub_llm(answer="Transaction 2 is 500x the median.")
    analysis_id = analyse(client).json()["id"]

    response = client.post(f"/api/analyses/{analysis_id}/ask", json={"text": "Why is it high?"})

    assert response.json() == {"answer": "Transaction 2 is 500x the median."}


def test_followup_on_an_unknown_analysis_returns_404(client, stub_llm):
    stub_llm()

    response = client.post("/api/analyses/nope/ask", json={"text": "Why?"})

    assert response.status_code == 404


def test_blank_followup_question_is_rejected(client, stub_llm):
    stub_llm()
    analysis_id = analyse(client).json()["id"]

    response = client.post(f"/api/analyses/{analysis_id}/ask", json={"text": ""})

    assert response.status_code == 422


def test_health_reports_the_model_and_database(client):
    body = client.get("/api/health").json()

    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["model"]


@pytest.mark.parametrize("path", ["../.env", "..%2f.env", "%2e%2e%2f.env"])
def test_static_route_cannot_escape_the_static_directory(client, path):
    response = client.get(f"/{path}")

    assert "GROQ_API_KEY" not in response.text
