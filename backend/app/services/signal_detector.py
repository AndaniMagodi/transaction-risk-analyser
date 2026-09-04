import statistics
from collections import Counter


class SignalDetector:
    """Computes exact statistical signals over a transaction batch.

    Pure arithmetic with no LLM dependency, so the model is given verified
    numbers to reason about instead of being asked to do the maths itself."""

    ROUND_NUMBER_DIVISOR = 1000
    ROUND_NUMBER_MIN_AMOUNT = 5000
    OUTLIER_STDEV_MULTIPLIER = 3
    TOP_AMOUNTS = 5
    MAX_LISTED_PER_SIGNAL = 10

    def detect(self, transactions: list[dict]) -> dict:
        amounts = [self._amount(t) for t in transactions]
        if not amounts:
            return {"transaction_count": 0}

        return {
            "transaction_count": len(transactions),
            "totals": self._totals(amounts),
            "largest_transactions": self._largest(transactions),
            "duplicates": self._duplicates(transactions),
            "round_number_amounts": self._round_numbers(transactions),
            "amount_outliers": self._outliers(transactions, amounts),
            "repeated_merchants": self._repeated_merchants(transactions),
            "busiest_dates": self._busiest_dates(transactions),
        }

    @staticmethod
    def _amount(transaction: dict) -> float:
        try:
            return float(transaction.get("amount") or 0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _label(transaction: dict) -> str:
        return str(transaction.get("id"))

    def _totals(self, amounts: list[float]) -> dict:
        return {
            "sum": round(sum(amounts), 2),
            "mean": round(statistics.fmean(amounts), 2),
            "median": round(statistics.median(amounts), 2),
            "min": round(min(amounts), 2),
            "max": round(max(amounts), 2),
            "stdev": round(statistics.stdev(amounts), 2) if len(amounts) > 1 else 0.0,
        }

    def _largest(self, transactions: list[dict]) -> list[dict]:
        ranked = sorted(transactions, key=self._amount, reverse=True)
        return [
            {
                "id": self._label(t),
                "amount": self._amount(t),
                "merchant": t.get("merchant"),
            }
            for t in ranked[: self.TOP_AMOUNTS]
        ]

    def _duplicates(self, transactions: list[dict]) -> list[dict]:
        groups: dict[tuple, list[str]] = {}
        for t in transactions:
            key = (t.get("merchant"), self._amount(t), t.get("date"))
            groups.setdefault(key, []).append(self._label(t))

        duplicates = [
            {
                "merchant": merchant,
                "amount": amount,
                "date": date,
                "occurrences": len(ids),
                "transaction_ids": ids,
            }
            for (merchant, amount, date), ids in groups.items()
            if len(ids) > 1
        ]
        duplicates.sort(key=lambda d: d["occurrences"], reverse=True)
        return duplicates[: self.MAX_LISTED_PER_SIGNAL]

    def _round_numbers(self, transactions: list[dict]) -> list[dict]:
        matches = [
            {
                "id": self._label(t),
                "amount": self._amount(t),
                "merchant": t.get("merchant"),
            }
            for t in transactions
            if self._amount(t) >= self.ROUND_NUMBER_MIN_AMOUNT
            and self._amount(t) % self.ROUND_NUMBER_DIVISOR == 0
        ]
        matches.sort(key=lambda m: m["amount"], reverse=True)
        return matches[: self.MAX_LISTED_PER_SIGNAL]

    def _outliers(self, transactions: list[dict], amounts: list[float]) -> list[dict]:
        if len(amounts) < 3:
            return []

        mean = statistics.fmean(amounts)
        stdev = statistics.stdev(amounts)
        if stdev == 0:
            return []

        threshold = mean + self.OUTLIER_STDEV_MULTIPLIER * stdev
        matches = [
            {
                "id": self._label(t),
                "amount": self._amount(t),
                "merchant": t.get("merchant"),
                "stdevs_above_mean": round((self._amount(t) - mean) / stdev, 2),
            }
            for t in transactions
            if self._amount(t) > threshold
        ]
        matches.sort(key=lambda m: m["stdevs_above_mean"], reverse=True)
        return matches[: self.MAX_LISTED_PER_SIGNAL]

    def _repeated_merchants(self, transactions: list[dict]) -> list[dict]:
        counts = Counter(str(t.get("merchant")) for t in transactions)
        return [
            {"merchant": merchant, "transaction_count": count}
            for merchant, count in counts.most_common(self.MAX_LISTED_PER_SIGNAL)
            if count > 1
        ]

    def _busiest_dates(self, transactions: list[dict]) -> list[dict]:
        counts = Counter(str(t.get("date")) for t in transactions)
        return [
            {"date": date, "transaction_count": count}
            for date, count in counts.most_common(self.MAX_LISTED_PER_SIGNAL)
            if count > 1
        ]


signal_detector = SignalDetector()
