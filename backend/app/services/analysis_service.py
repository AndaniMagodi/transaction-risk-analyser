import json
import logging
import os

from groq import Groq
from dotenv import load_dotenv
from pydantic import ValidationError

from app.schemas import AnalysisResult
from app.services.batch_processor import batch_processor
from app.services.signal_detector import signal_detector

load_dotenv()

logger = logging.getLogger(__name__)


class AnalysisServiceError(Exception):
    pass


class MalformedResponseError(AnalysisServiceError):
    pass


class RiskAnalysisService:
    MAX_RETRIES = 2
    MAX_FLAGS = 10
    REQUEST_TIMEOUT_SECONDS = 60.0
    DEFAULT_MODEL = "openai/gpt-oss-20b"
    SEVERITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}

    def __init__(self):
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GROQ_API_KEY is not set. Add it to backend/.env before starting the app."
            )
        self.model = os.getenv("GROQ_MODEL", self.DEFAULT_MODEL)
        self.client = Groq(
            api_key=api_key,
            timeout=self.REQUEST_TIMEOUT_SECONDS,
            max_retries=2,
        )

    def analyse_transactions_batched(self, transactions: list[dict]) -> dict:
        """Public entrypoint for routes. Transparently chunks large inputs."""
        return batch_processor.analyse_in_batches(
            transactions, analyse_fn=self.analyse_transactions
        )

    def analyse_transactions(self, transactions: list[dict]) -> dict:
        prompt = self._build_prompt(transactions)

        last_error: Exception | None = None
        for attempt in range(self.MAX_RETRIES + 1):
            try:
                response_text = self._call_model(prompt, retry_attempt=attempt)
                parsed = self._extract_json(response_text)
                result = AnalysisResult.model_validate(parsed).model_dump()
                result["flags"] = self._reconcile_flags(result["flags"], transactions)
                return result
            except (MalformedResponseError, ValidationError) as e:
                last_error = e
                logger.warning(
                    "Attempt %s/%s produced an unusable response: %s",
                    attempt + 1,
                    self.MAX_RETRIES + 1,
                    e,
                )

        raise MalformedResponseError(
            f"LLM did not return a valid schema-conformant response after "
            f"{self.MAX_RETRIES + 1} attempts"
        ) from last_error

    def answer_followup(
        self, transactions: list[dict], prior_result: dict, question: str
    ) -> str:
        prompt = f"""{self._currency_instruction()}

Transactions (JSON array):
{json.dumps(transactions, indent=2, default=str)}

Your prior analysis:
{json.dumps(prior_result, indent=2, default=str)}

The user is now asking a follow-up question about this specific analysis:
"{question}"

Answer the question directly, in plain English, using only the transaction
data and your prior analysis above as evidence. If the question can't be
answered from the available data, say so plainly. Do not return JSON —
respond with a short, clear, plain-text answer only (2-5 sentences)."""

        return self._complete(
            [{"role": "user", "content": prompt}], max_tokens=512
        )

    @staticmethod
    def _currency_instruction() -> str:
        return (
            "You are a financial risk analyst. All transaction amounts are in "
            'South African Rand (ZAR). Always refer to amounts using "R" or '
            '"Rand", never dollars or "$".'
        )

    def _build_prompt(self, transactions: list[dict]) -> str:
        transactions_json = json.dumps(transactions, indent=2, default=str)
        signals_json = json.dumps(
            signal_detector.detect(transactions), indent=2, default=str
        )

        return f"""{self._currency_instruction()}

Transactions (JSON array):
{transactions_json}

Precomputed signals for this exact batch:
{signals_json}

The signals above were calculated programmatically and are correct. Use them as
your evidence and never contradict them with your own arithmetic.

Return this exact JSON structure:
{{
  "risk_score": <integer 0-100>,
  "risk_level": "<Low|Medium|High|Critical>",
  "summary": "<2-3 sentence plain English summary of what you found>",
  "flags": [
    {{
      "transaction_id": "<the exact value of that transaction's id field>",
      "reason": "<why this transaction is flagged>",
      "severity": "<Low|Medium|High|Critical>"
    }}
  ],
  "recommendations": ["<recommendation 1>", "<recommendation 2>"]
}}

Flag transactions that show: unusually large amounts, duplicate entries, round
number patterns, rapid succession transactions, unusual merchants, or amounts
that deviate significantly from the norm.

Important: "transaction_id" must copy the "id" field of a transaction listed
above exactly. Never invent an id and never use a positional index.

Important: include at most the {self.MAX_FLAGS} most severe flags, ordered by severity (most severe first). Do not include more than {self.MAX_FLAGS} entries in "flags" even if more transactions look suspicious — summarise the rest in "summary" instead.

Important: risk_score must be a whole integer, not a decimal."""

    def _call_model(self, prompt: str, retry_attempt: int) -> str:
        messages = [{"role": "user", "content": prompt}]

        if retry_attempt > 0:
            messages.append({
                "role": "user",
                "content": (
                    "Your previous response was not valid JSON matching the "
                    "required schema. Return ONLY the JSON object, with no "
                    "markdown fences and no extra text."
                ),
            })

        return self._complete(messages, max_tokens=2048)

    def _complete(self, messages: list[dict], max_tokens: int) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.2,
                max_tokens=max_tokens,
            )
        except Exception as e:
            logger.error(
                "Groq call to model %s failed: %s: %s", self.model, type(e).__name__, e
            )
            raise AnalysisServiceError("LLM request failed") from e

        if not response.choices:
            raise MalformedResponseError("LLM returned no choices")

        content = response.choices[0].message.content
        if not content or not content.strip():
            raise MalformedResponseError("LLM returned an empty response")

        return content.strip()

    def _reconcile_flags(self, flags: list[dict], transactions: list[dict]) -> list[dict]:
        known_ids = {str(t.get("id")): t.get("id") for t in transactions}

        resolved: dict[str, dict] = {}
        for flag in flags:
            key = str(flag["transaction_id"]).strip()
            if key not in known_ids:
                logger.warning("Dropping flag for unknown transaction id %r", key)
                continue

            flag = {**flag, "transaction_id": known_ids[key]}
            existing = resolved.get(key)
            if existing is None or self._severity_rank(flag) < self._severity_rank(existing):
                resolved[key] = flag

        ordered = sorted(resolved.values(), key=self._severity_rank)
        return ordered[: self.MAX_FLAGS]

    @classmethod
    def _severity_rank(cls, flag: dict) -> int:
        return cls.SEVERITY_ORDER.get(flag.get("severity"), len(cls.SEVERITY_ORDER))

    @staticmethod
    def _extract_json(response_text: str) -> dict:
        start = response_text.find("{")
        if start == -1:
            raise MalformedResponseError("No JSON object found in LLM response")

        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(response_text)):
            char = response_text[index]

            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue

            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return RiskAnalysisService._load_json(
                        response_text[start : index + 1]
                    )

        raise MalformedResponseError("LLM response contains an unterminated JSON object")

    @staticmethod
    def _load_json(raw: str) -> dict:
        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            raise MalformedResponseError("LLM returned invalid JSON") from e


risk_service = RiskAnalysisService()
