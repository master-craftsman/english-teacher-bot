"""Суммы и валюты: форматирование и разбор ввода учителя."""

import re
from decimal import Decimal, InvalidOperation

CURRENCY_SYMBOLS = {
    "RUB": "₽", "USD": "$", "EUR": "€", "KZT": "₸", "UAH": "₴", "GBP": "£", "GEL": "₾",
    "AMD": "֏", "TRY": "₺", "BYN": "Br", "UZS": "сўм", "KGS": "сом", "CNY": "¥", "JPY": "¥",
    "PLN": "zł", "AED": "AED", "ILS": "₪", "INR": "₹", "CHF": "CHF", "CAD": "C$", "AUD": "A$",
}  # fmt: skip

# Что учитель может написать вместо кода валюты
_ALIASES = {
    "₽": "RUB", "р": "RUB", "руб": "RUB", "рублей": "RUB", "rub": "RUB",
    "$": "USD", "usd": "USD", "долл": "USD", "€": "EUR", "eur": "EUR", "евро": "EUR",
    "₸": "KZT", "тг": "KZT", "тенге": "KZT", "kzt": "KZT", "₴": "UAH", "грн": "UAH",
    "£": "GBP", "₾": "GEL", "лари": "GEL", "֏": "AMD", "драм": "AMD", "₺": "TRY",
}  # fmt: skip


def symbol(currency: str) -> str:
    return CURRENCY_SYMBOLS.get(currency, currency)


def money(amount: Decimal | int, currency: str) -> str:
    """6000 ₽, 25,50 $"""
    value = Decimal(amount).quantize(Decimal("0.01"))
    text = f"{value:.2f}"
    text = text[:-3] if text.endswith(".00") else text.replace(".", ",")
    return f"{text} {symbol(currency)}"


def parse_amount(text: str) -> Decimal | None:
    cleaned = text.strip().replace(" ", "").replace(",", ".")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not value.is_finite() or value <= 0 or value > Decimal(100000000):
        return None
    return value.quantize(Decimal("0.01"))


def parse_currency(token: str, allowed: list[str]) -> str | None:
    token = token.strip()
    code = _ALIASES.get(token.lower(), token.upper())
    return code if code in allowed else None


_PACKAGE_RE = re.compile(r"^\s*(\d+)\s+(\d[\d\s]*(?:[.,]\d{1,2})?)\s*(\S+)?\s*$")


def parse_package(text: str, allowed: list[str]) -> tuple[int, Decimal, str | None] | None:
    """«8 6000», «2 1800 ₽», «4 100 USD», «2 25,50$» → (занятий, сумма, валюта|None)."""
    text = text.strip()
    # «25,50$» → «25,50 $»
    text = re.sub(r"(\d)([^\d\s.,])", r"\1 \2", text)
    m = _PACKAGE_RE.match(text)
    if not m:
        return None
    lessons = int(m.group(1))
    amount = parse_amount(m.group(2))
    if not (0 < lessons <= 500) or amount is None:
        return None
    currency = None
    if m.group(3):
        currency = parse_currency(m.group(3), allowed)
        if currency is None:
            return None
    return lessons, amount, currency
