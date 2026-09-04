import pytest

from app.services.analysis_service import (
    MalformedResponseError,
    RiskAnalysisService,
    risk_service,
)


def txn(id, amount=100):
    return {"id": id, "amount": amount, "merchant": "Shoprite", "date": "2026-06-15"}


def flag(transaction_id, severity="High"):
    return {"transaction_id": transaction_id, "reason": "Large amount", "severity": severity}


def test_plain_json_is_extracted():
    assert RiskAnalysisService._extract_json('{"risk_score": 40}') == {"risk_score": 40}


def test_json_inside_markdown_fences_is_extracted():
    raw = 'Here you go:\n```json\n{"risk_score": 40}\n```\nHope that helps!'

    assert RiskAnalysisService._extract_json(raw) == {"risk_score": 40}


def test_trailing_prose_containing_braces_is_ignored():
    raw = '{"risk_score": 40}\n\nNote: use {curly braces} carefully.'

    assert RiskAnalysisService._extract_json(raw) == {"risk_score": 40}


def test_nested_objects_are_preserved():
    raw = 'Result: {"a": {"b": {"c": 1}}} done'

    assert RiskAnalysisService._extract_json(raw) == {"a": {"b": {"c": 1}}}


def test_braces_inside_strings_do_not_end_the_object():
    raw = '{"summary": "spend of R1 000 } looks odd", "risk_score": 10}'

    parsed = RiskAnalysisService._extract_json(raw)

    assert parsed["risk_score"] == 10


def test_escaped_quote_inside_a_string_is_handled():
    raw = '{"summary": "merchant \\"Cash\\" is unusual", "risk_score": 10}'

    assert RiskAnalysisService._extract_json(raw)["risk_score"] == 10


def test_response_without_json_is_rejected():
    with pytest.raises(MalformedResponseError):
        RiskAnalysisService._extract_json("I cannot help with that.")


def test_truncated_json_is_rejected():
    with pytest.raises(MalformedResponseError):
        RiskAnalysisService._extract_json('{"risk_score": 40, "flags": [')


def test_object_is_unwrapped_from_a_surrounding_array():
    assert RiskAnalysisService._extract_json('[{"risk_score": 40}]') == {"risk_score": 40}


def test_hallucinated_transaction_ids_are_dropped():
    transactions = [txn(1), txn(2)]

    reconciled = risk_service._reconcile_flags([flag(1), flag(99)], transactions)

    assert [f["transaction_id"] for f in reconciled] == [1]


def test_string_ids_from_the_model_are_mapped_back_to_original_types():
    reconciled = risk_service._reconcile_flags([flag("1")], [txn(1)])

    assert reconciled[0]["transaction_id"] == 1


def test_duplicate_flags_keep_the_highest_severity():
    reconciled = risk_service._reconcile_flags(
        [flag(1, "Low"), flag(1, "Critical")], [txn(1)]
    )

    assert len(reconciled) == 1
    assert reconciled[0]["severity"] == "Critical"


def test_reconciled_flags_are_severity_ordered_and_capped():
    transactions = [txn(i) for i in range(1, 21)]
    flags = [flag(i, "Low") for i in range(1, 21)]
    flags.append(flag(20, "Critical"))

    reconciled = risk_service._reconcile_flags(flags, transactions)

    assert len(reconciled) == risk_service.MAX_FLAGS
    assert reconciled[0]["severity"] == "Critical"
