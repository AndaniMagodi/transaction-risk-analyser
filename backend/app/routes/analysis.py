import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas import AnalyseRequest, AskRequest
from app.services.analysis_service import (
    risk_service,
    AnalysisServiceError,
    MalformedResponseError,
)
from app.models.db_models import AnalysisDB
from app.database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["analysis"])

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def load_analysis(db: Session, analysis_id: str) -> AnalysisDB:
    analysis = db.get(AnalysisDB, analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return analysis


def serialise_summary(analysis: AnalysisDB) -> dict:
    return {
        "id": analysis.id,
        "created_at": as_utc_iso(analysis.created_at),
        "account_name": analysis.account_name,
        "risk_score": analysis.risk_score,
        "risk_level": analysis.risk_level,
        "total_transactions": analysis.total_transactions,
        "flagged_transactions": analysis.flagged_transactions,
        "summary": analysis.summary,
    }


def serialise_detail(analysis: AnalysisDB) -> dict:
    return {
        **serialise_summary(analysis),
        "flags": analysis.flags,
        "recommendations": analysis.recommendations,
        "transactions": analysis.transactions,
    }


def scoped_to_account(statement, account: str | None):
    if account:
        return statement.where(AnalysisDB.account_name == account)
    return statement


@router.post("/analyze")
def analyse(payload: AnalyseRequest, db: Session = Depends(get_db)):
    transactions = [t.model_dump() for t in payload.transactions]

    try:
        result = risk_service.analyse_transactions_batched(transactions)
    except MalformedResponseError as e:
        logger.warning("LLM returned malformed response: %s", e)
        raise HTTPException(status_code=502, detail=str(e))
    except AnalysisServiceError as e:
        logger.error("LLM request failed: %s", e)
        raise HTTPException(status_code=502, detail=str(e))

    analysis_id = str(uuid.uuid4())
    analysis = AnalysisDB(
        id=analysis_id,
        created_at=utcnow(),
        account_name=payload.account_name,
        transactions=transactions,
        risk_score=result["risk_score"],
        risk_level=result["risk_level"],
        summary=result["summary"],
        flags=result["flags"],
        recommendations=result["recommendations"],
        total_transactions=len(transactions),
        flagged_transactions=len(result["flags"]),
    )

    try:
        db.add(analysis)
        db.commit()
    except SQLAlchemyError as e:
        db.rollback()
        logger.error("Failed to persist analysis %s: %s", analysis_id, e)
        raise HTTPException(
            status_code=500,
            detail="Analysis completed but could not be saved",
        )

    return {**result, "id": analysis_id}


@router.post("/analyses/{analysis_id}/ask")
def ask_about_analysis(
    analysis_id: str, payload: AskRequest, db: Session = Depends(get_db)
):
    analysis = load_analysis(db, analysis_id)

    try:
        answer = risk_service.answer_followup(
            transactions=analysis.transactions,
            prior_result={
                "risk_score": analysis.risk_score,
                "risk_level": analysis.risk_level,
                "summary": analysis.summary,
                "flags": analysis.flags,
            },
            question=payload.text,
        )
    except AnalysisServiceError as e:
        logger.error("Follow-up question failed for %s: %s", analysis_id, e)
        raise HTTPException(status_code=502, detail=str(e))

    return {"answer": answer}


@router.get("/accounts")
def get_accounts(db: Session = Depends(get_db)):
    statement = (
        select(AnalysisDB.account_name)
        .where(AnalysisDB.account_name.isnot(None))
        .distinct()
        .order_by(AnalysisDB.account_name)
    )
    return list(db.scalars(statement))


@router.get("/dashboard")
def get_dashboard(account: str | None = Query(None), db: Session = Depends(get_db)):
    totals = db.execute(
        scoped_to_account(
            select(
                func.count(AnalysisDB.id),
                func.coalesce(func.sum(AnalysisDB.total_transactions), 0),
                func.coalesce(func.sum(AnalysisDB.flagged_transactions), 0),
                func.coalesce(func.avg(AnalysisDB.risk_score), 0),
            ),
            account,
        )
    ).one()

    total_analyses, total_transactions, flagged_transactions, average_risk_score = totals

    if not total_analyses:
        return {
            "total_analyses": 0,
            "total_transactions": 0,
            "flagged_transactions": 0,
            "average_risk_score": 0,
            "risk_level": "Low",
        }

    latest_level = db.scalars(
        scoped_to_account(
            select(AnalysisDB.risk_level).order_by(AnalysisDB.created_at.desc()),
            account,
        ).limit(1)
    ).first()

    return {
        "total_analyses": total_analyses,
        "total_transactions": int(total_transactions),
        "flagged_transactions": int(flagged_transactions),
        "average_risk_score": round(float(average_risk_score)),
        "risk_level": latest_level or "Low",
    }


@router.get("/analyses")
def get_analyses(
    account: str | None = Query(None),
    limit: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    statement = (
        scoped_to_account(select(AnalysisDB), account)
        .order_by(AnalysisDB.created_at.desc(), AnalysisDB.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [serialise_summary(a) for a in db.scalars(statement)]


@router.get("/analyses/{analysis_id}")
def get_analysis_detail(analysis_id: str, db: Session = Depends(get_db)):
    return serialise_detail(load_analysis(db, analysis_id))


@router.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except SQLAlchemyError as e:
        logger.error("Database health check failed: %s", e)
        database = "unavailable"

    return {
        "status": "ok" if database == "ok" else "degraded",
        "model": risk_service.model,
        "database": database,
    }
