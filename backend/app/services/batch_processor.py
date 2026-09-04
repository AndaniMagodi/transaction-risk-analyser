import json
import math
from concurrent.futures import ThreadPoolExecutor
from typing import Callable


class BatchProcessor:
    """Chunks large transaction lists and merges per-batch LLM results.
    Pure data-shaping logic with no Groq dependency — takes the actual
    LLM-calling function as an argument so it stays independently testable."""

    MAX_INPUT_TOKENS_PER_BATCH = 6000
    CHARS_PER_TOKEN_ESTIMATE = 4
    MAX_FLAGS = 10
    MAX_RECOMMENDATIONS = 10
    MAX_CONCURRENT_BATCHES = 4
    MERGED_SUMMARY_BATCHES = 3
    SEVERITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    LEVEL_ORDER = ["Low", "Medium", "High", "Critical"]

    def analyse_in_batches(
        self,
        transactions: list[dict],
        analyse_fn: Callable[[list[dict]], dict],
    ) -> dict:
        batches = self._chunk_transactions(transactions)
        if len(batches) == 1:
            return analyse_fn(batches[0])

        batch_results = self._run_batches(batches, analyse_fn)
        return self._merge_results(batch_results)

    def _run_batches(
        self,
        batches: list[list[dict]],
        analyse_fn: Callable[[list[dict]], dict],
    ) -> list[dict]:
        workers = min(self.MAX_CONCURRENT_BATCHES, len(batches))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            return list(executor.map(analyse_fn, batches))

    def _estimate_tokens(self, transactions: list[dict]) -> int:
        raw = json.dumps(transactions, default=str)
        return len(raw) // self.CHARS_PER_TOKEN_ESTIMATE

    def _chunk_transactions(self, transactions: list[dict]) -> list[list[dict]]:
        if not transactions:
            return [[]]

        total_tokens = self._estimate_tokens(transactions)
        if total_tokens <= self.MAX_INPUT_TOKENS_PER_BATCH:
            return [transactions]

        num_batches = math.ceil(total_tokens / self.MAX_INPUT_TOKENS_PER_BATCH)
        batch_size = max(1, math.ceil(len(transactions) / num_batches))
        return [
            transactions[i : i + batch_size]
            for i in range(0, len(transactions), batch_size)
        ]

    def _merge_results(self, results: list[dict]) -> dict:
        if not results:
            raise ValueError("Cannot merge an empty list of batch results")

        all_flags = [flag for r in results for flag in r["flags"]]
        top_flags = sorted(all_flags, key=self._severity_rank)[: self.MAX_FLAGS]

        scores = [r["risk_score"] for r in results]
        overall_score = round(max(scores) * 0.6 + (sum(scores) / len(scores)) * 0.4)
        overall_level = max(
            (r["risk_level"] for r in results), key=self._level_rank
        )

        return {
            "risk_score": min(max(overall_score, 0), 100),
            "risk_level": overall_level,
            "summary": self._merge_summaries(results, len(all_flags), overall_level),
            "flags": top_flags,
            "recommendations": self._merge_recommendations(results),
        }

    @classmethod
    def _severity_rank(cls, flag: dict) -> int:
        return cls.SEVERITY_ORDER.get(flag.get("severity"), len(cls.SEVERITY_ORDER))

    @classmethod
    def _level_rank(cls, level: str) -> int:
        return cls.LEVEL_ORDER.index(level) if level in cls.LEVEL_ORDER else 0

    def _merge_summaries(
        self, results: list[dict], total_flags: int, overall_level: str
    ) -> str:
        ranked = sorted(results, key=lambda r: r["risk_score"], reverse=True)
        highlights = [
            r["summary"].strip()
            for r in ranked[: self.MERGED_SUMMARY_BATCHES]
            if r.get("summary", "").strip()
        ]

        header = (
            f"Analysed {len(results)} batches covering all submitted transactions. "
            f"{total_flags} total flags raised; highest-severity batch reached "
            f"{overall_level} risk."
        )
        return " ".join([header, *highlights])

    def _merge_recommendations(self, results: list[dict]) -> list[str]:
        seen, recommendations = set(), []
        for r in results:
            for rec in r["recommendations"]:
                key = rec.strip().lower()
                if key and key not in seen:
                    seen.add(key)
                    recommendations.append(rec.strip())
        return recommendations[: self.MAX_RECOMMENDATIONS]


batch_processor = BatchProcessor()
