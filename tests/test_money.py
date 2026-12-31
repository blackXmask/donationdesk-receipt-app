import pytest

from receipts import (
    amount_in_words,
    format_indian_rupees,
    indian_number_words,
    parse_amount_to_paise,
)


@pytest.mark.parametrize(
    "paise,expected",
    [
        (0, "Rupees Zero Only"),
        (100, "Rupees One Only"),
        (12500050, "Rupees One Lakh Twenty-Five Thousand and Fifty Paise Only"),
        (1_000_000_000, "Rupees One Crore Only"),
        (12_345_678_900, "Rupees Twelve Crore Thirty-Four Lakh Fifty-Six Thousand Seven Hundred Eighty-Nine Only"),
        (123456789012, "Rupees One Hundred Twenty-Three Crore Forty-Five Lakh Sixty-Seven Thousand Eight Hundred Ninety and Twelve Paise Only"),
        (5, "Rupees Zero and Five Paise Only"),
    ],
)
def test_amount_in_words_indian_system(paise, expected):
    assert amount_in_words(paise) == expected


@pytest.mark.parametrize(
    "paise,expected",
    [
        (0, "₹ 0.00"),
        (5, "₹ 0.05"),
        (100000, "₹ 1,000.00"),
        (12500050, "₹ 1,25,000.50"),
        (1000000000, "₹ 1,00,00,000.00"),
        (12345678900, "₹ 12,34,56,789.00"),
    ],
)
def test_format_indian_rupees(paise, expected):
    assert format_indian_rupees(paise) == expected


def test_format_without_symbol():
    assert format_indian_rupees(2500050, with_symbol=False) == "25,000.50"


def test_indian_number_words_simple():
    assert indian_number_words(0) == "Zero"
    assert indian_number_words(21) == "Twenty-One"
    assert indian_number_words(105) == "One Hundred Five"
    assert indian_number_words(100000) == "One Lakh"
    assert indian_number_words(10000000) == "One Crore"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("25000", 2500000),
        ("25,000.50", 2500050),
        ("₹ 1,234.5", 123450),
        ("100.00", 10000),
        ("100.000", 10000),
        ("Rs. 500", 50000),
        ("INR 99.99", 9999),
        (" 0.01 ", 1),
    ],
)
def test_parse_amount_valid(raw, expected):
    assert parse_amount_to_paise(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "abc", "0", "-5", "12.345", "NaN", "Infinity", "1,2,3.4.5", "1000000000.01"],
)
def test_parse_amount_invalid(raw):
    with pytest.raises(ValueError):
        parse_amount_to_paise(raw)
