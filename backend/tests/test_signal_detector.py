from app.services.signal_detector import signal_detector


def txn(id, amount, merchant="Shoprite", date="2026-06-15"):
    return {"id": id, "amount": amount, "merchant": merchant, "date": date}


def test_empty_batch_reports_zero_count():
    assert signal_detector.detect([]) == {"transaction_count": 0}


def test_totals_are_exact():
    signals = signal_detector.detect([txn(1, 100), txn(2, 200), txn(3, 300)])

    assert signals["transaction_count"] == 3
    assert signals["totals"]["sum"] == 600
    assert signals["totals"]["mean"] == 200
    assert signals["totals"]["median"] == 200
    assert signals["totals"]["max"] == 300


def test_duplicates_group_on_merchant_amount_and_date():
    signals = signal_detector.detect(
        [txn(1, 500), txn(2, 500), txn(3, 500, merchant="Checkers")]
    )

    duplicates = signals["duplicates"]
    assert len(duplicates) == 1
    assert duplicates[0]["occurrences"] == 2
    assert duplicates[0]["transaction_ids"] == ["1", "2"]


def test_round_numbers_ignore_small_amounts():
    signals = signal_detector.detect([txn(1, 1000), txn(2, 50000), txn(3, 12345)])

    flagged = {m["id"] for m in signals["round_number_amounts"]}
    assert flagged == {"2"}


def test_outliers_are_ranked_by_deviation():
    transactions = [txn(i, 100) for i in range(1, 11)] + [txn(99, 100000)]

    outliers = signal_detector.detect(transactions)["amount_outliers"]

    assert [o["id"] for o in outliers] == ["99"]
    assert outliers[0]["stdevs_above_mean"] > 3


def test_identical_amounts_produce_no_outliers():
    transactions = [txn(i, 100) for i in range(1, 6)]

    assert signal_detector.detect(transactions)["amount_outliers"] == []


def test_non_numeric_amount_is_treated_as_zero():
    signals = signal_detector.detect([txn(1, "not-a-number"), txn(2, 100)])

    assert signals["totals"]["min"] == 0
    assert signals["totals"]["max"] == 100
