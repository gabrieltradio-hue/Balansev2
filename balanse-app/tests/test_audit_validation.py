"""Audit fixes S1, S5, S6, S7 in balanse/validation.py."""
import io
from datetime import date
from unittest import mock

import pandas as pd
import pytest

from balanse import clock, validation

TODAY = date(2026, 12, 8)


def frame(text):
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)


def test_s1_future_check_uses_clock_today():
    with mock.patch.object(clock, "today", return_value=date(2026, 1, 1)):
        value, problem = validation.parse_date("2026-06-01", "Date")
    assert value is None and "future" in problem
    with mock.patch.object(clock, "today", return_value=date(2026, 12, 1)):
        value, problem = validation.parse_date("2026-06-01", "Date")
    assert value == date(2026, 6, 1) and problem is None


@pytest.mark.parametrize("text,expected", [("1,234", 1234), ("1,234.50", 1234.5), ("-1,234,567", -1234567), ("12", 12)])
def test_s5_valid_thousands(text, expected):
    assert validation.parse_number(text, "Qty", minimum=None) == (expected, None)


@pytest.mark.parametrize("text", ["1,5", "2,50", "1,23", "12,34,567", ",5", "1,2345"])
def test_s5_bad_comma_rejected(text):
    number, problem = validation.parse_number(text, "Qty")
    assert number is None and "not a thousands separator" in problem and "Use a dot" in problem


def test_s6_dates():
    assert validation.parse_date("11/25/2026", "D", today=TODAY) == (date(2026, 11, 25), None)
    assert validation.parse_date("05/05/2026", "D", today=TODAY) == (date(2026, 5, 5), None)
    assert validation.parse_date("2026/04/03", "D", today=TODAY) == (date(2026, 4, 3), None)
    assert validation.parse_date("2026-04-03", "D", today=TODAY) == (date(2026, 4, 3), None)
    value, problem = validation.parse_date("03/04/2026", "D", today=TODAY)
    assert value is None and "YYYY-MM-DD" in problem and "2026-04-03" in problem
    value, problem = validation.parse_date("11/06/2026", "D", today=TODAY)
    assert value is None and "ambiguous" in problem


PRODUCTS = {"demo a": {"id": 7, "name": "Demo A"}}


def _sales(text, saved):
    return validation.check_sales_csv(frame(text), products_by_name=PRODUCTS, existing_sales=saved, today=TODAY)


def test_s7_repeated_sales_counted_not_collapsed():
    text = "product,date,qty\nDemo A,2026-11-01,1\nDemo A,2026-11-01,1\nDemo A,2026-11-01,1\n"
    saved = [(7, date(2026, 11, 1), 1.0)]
    valid, rejected, problems = _sales(text, saved)
    assert problems == [] and len(valid) == 2
    assert [r["row"] for r in rejected] == [2]
    assert "already saved" in rejected[0]["problem"] and "counting it twice" in rejected[0]["problem"]


def test_s7_reimport_of_whole_file_skips_everything():
    text = "product,date,qty\nDemo A,2026-11-01,1\nDemo A,2026-11-01,1\n"
    saved = [(7, date(2026, 11, 1), 1.0)] * 2
    valid, rejected, _ = _sales(text, saved)
    assert valid == [] and len(rejected) == 2


def test_s7_repeats_in_file_accepted_when_nothing_saved():
    text = "product,date,qty\nDemo A,2026-11-01,1\nDemo A,2026-11-01,1\n"
    valid, rejected, _ = _sales(text, [])
    assert len(valid) == 2 and rejected == []
