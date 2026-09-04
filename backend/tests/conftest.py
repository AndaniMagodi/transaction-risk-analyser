import os
import tempfile
from pathlib import Path

os.environ.setdefault("GROQ_API_KEY", "test-key")

TEST_DB_PATH = Path(tempfile.gettempdir()) / "risk_analyser_tests.db"
os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{TEST_DB_PATH}"

import pytest
from fastapi.testclient import TestClient

from app.database import engine, get_db
from app.main import app
from app.models.db_models import Base
from app.services.analysis_service import risk_service


@pytest.fixture
def db_session():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = next(get_db())
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db_session):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def stub_llm(monkeypatch):
    def apply(result=None, answer="Because the amount is unusually large."):
        payload = result or {
            "risk_score": 72,
            "risk_level": "High",
            "summary": "Two large cash transactions stand out.",
            "flags": [
                {"transaction_id": 2, "reason": "Unusually large", "severity": "High"}
            ],
            "recommendations": ["Verify the recipient"],
        }
        monkeypatch.setattr(
            risk_service, "analyse_transactions_batched", lambda transactions: payload
        )
        monkeypatch.setattr(
            risk_service,
            "answer_followup",
            lambda transactions, prior_result, question: answer,
        )
        return payload

    return apply
