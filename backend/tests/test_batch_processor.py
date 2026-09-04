from threading import Lock

import pytest

from app.services.batch_processor import batch_processor


def txn(id, amount=100):
    return {"id": id, "amount": amount, "merchant": "Shoprite", "date": "2026-06-15"}


def result(score, level, flags=None, recommendations=None, summary="Batch summary."):
    return {
        "risk_score": score,
        "risk_level": level,
        "summary": summary,
        "flags": flags or [],
        "recommendations": recommendations or [],
    }


def test_small_batch_is_passed_through_untouched():
    transactions = [txn(1), txn(2)]
    calls = []

    def analyse(batch):
        calls.append(batch)
        return result(10, "Low")

    batch_processor.analyse_in_batches(transactions, analyse_fn=analyse)

    assert calls == [transactions]


def test_large_batch_is_analysed_in_parallel_and_merged():
    transactions = [txn(i, amount=i) for i in range(1, 2001)]
    lock = Lock()
    analysed_ids = []

    def analyse(batch):
        with lock:
            analysed_ids.extend(t["id"] for t in batch)
        return result(20, "Low")

    merged = batch_processor.analyse_in_batches(transactions, analyse_fn=analyse)

    assert sorted(analysed_ids) == [t["id"] for t in transactions]
    assert merged["risk_score"] == 20


def test_chunking_covers_every_transaction_exactly_once():
    transactions = [txn(i, amount=i) for i in range(1, 2001)]

    batches = batch_processor._chunk_transactions(transactions)

    assert len(batches) > 1
    flattened = [t for batch in batches for t in batch]
    assert flattened == transactions


def test_merged_score_weights_worst_batch_above_the_average():
    results = [result(100, "Critical"), result(0, "Low")]

    merged = batch_processor._merge_results(results)

    assert merged["risk_score"] == 80
    assert merged["risk_level"] == "Critical"


def test_merged_score_stays_within_bounds():
    merged = batch_processor._merge_results([result(100, "Critical")] * 3)

    assert merged["risk_score"] == 100


def test_merged_flags_are_severity_ordered_and_capped():
    results = [
        result(50, "Medium", flags=[{"transaction_id": i, "reason": "r", "severity": "Low"}])
        for i in range(20)
    ]
    results.append(
        result(90, "Critical", flags=[{"transaction_id": "x", "reason": "r", "severity": "Critical"}])
    )

    merged = batch_processor._merge_results(results)

    assert len(merged["flags"]) == batch_processor.MAX_FLAGS
    assert merged["flags"][0]["severity"] == "Critical"


def test_recommendations_are_deduplicated_case_insensitively():
    results = [
        result(10, "Low", recommendations=["Review large transfers"]),
        result(20, "Low", recommendations=["review large transfers", "Verify merchants"]),
    ]

    merged = batch_processor._merge_results(results)

    assert merged["recommendations"] == ["Review large transfers", "Verify merchants"]


def test_merged_summary_keeps_the_highest_risk_batch_summaries():
    results = [
        result(10, "Low", summary="Quiet batch."),
        result(95, "Critical", summary="Two large cash withdrawals."),
    ]

    merged = batch_processor._merge_results(results)

    assert "Two large cash withdrawals." in merged["summary"]
    assert merged["summary"].startswith("Analysed 2 batches")


def test_merging_nothing_is_an_error():
    with pytest.raises(ValueError):
        batch_processor._merge_results([])


def test_unknown_risk_level_does_not_crash_the_merge():
    merged = batch_processor._merge_results([result(30, "Unknown"), result(40, "Medium")])

    assert merged["risk_level"] == "Medium"
