import math
from typing import Literal

from pydantic import BaseModel, Field, field_validator

MAX_TRANSACTIONS_PER_REQUEST = 2000

RiskLevel = Literal["Low", "Medium", "High", "Critical"]


class TransactionInput(BaseModel):
    id: int | str
    amount: float
    merchant: str = Field(min_length=1, max_length=200)
    date: str = Field(max_length=64)

    @field_validator("amount")
    @classmethod
    def amount_must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("amount must be a finite number")
        return value

    @field_validator("id")
    @classmethod
    def id_must_not_be_blank(cls, value: int | str) -> int | str:
        if isinstance(value, str) and not value.strip():
            raise ValueError("id must not be blank")
        return value


class AnalyseRequest(BaseModel):
    account_name: str = Field(min_length=1, max_length=120)
    transactions: list[TransactionInput] = Field(
        min_length=1, max_length=MAX_TRANSACTIONS_PER_REQUEST
    )

    @field_validator("account_name")
    @classmethod
    def strip_account_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("account_name must not be blank")
        return stripped


class FlagResult(BaseModel):
    transaction_id: str | int
    reason: str
    severity: RiskLevel


class AnalysisResult(BaseModel):
    risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    summary: str
    flags: list[FlagResult]
    recommendations: list[str]


class AskRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
