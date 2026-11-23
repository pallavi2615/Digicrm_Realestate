# app/services/currency_service.py
from decimal import Decimal, ROUND_HALF_UP
from datetime import date
from typing import Optional


# Demo ke liye hardcoded rates (base = GBP)
# Production mein yeh DB se aayenge
DEMO_RATES_TO_GBP = {
    "GBP": Decimal("1.0"),
    "USD": Decimal("0.79"),
    "EUR": Decimal("0.85"),
    "INR": Decimal("0.0095"),
    "AED": Decimal("0.21"),
    "CAD": Decimal("0.58"),
    "AUD": Decimal("0.52"),
}

CURRENCY_SYMBOLS = {
    "GBP": "£",
    "USD": "$",
    "EUR": "€",
    "INR": "₹",
    "AED": "AED ",
    "CAD": "C$",
    "AUD": "A$",
}

CURRENCY_NAMES = {
    "GBP": "British Pound",
    "USD": "US Dollar",
    "EUR": "Euro",
    "INR": "Indian Rupee",
    "AED": "UAE Dirham",
    "CAD": "Canadian Dollar",
    "AUD": "Australian Dollar",
}


def get_rate_to_base(from_currency: str, base_currency: str = "GBP") -> Decimal:
    """1 unit of from_currency = X units of base_currency"""
    if from_currency == base_currency:
        return Decimal("1.0")

    # from_currency -> GBP
    from_rate = DEMO_RATES_TO_GBP.get(from_currency)
    # base_currency -> GBP
    base_rate = DEMO_RATES_TO_GBP.get(base_currency)

    if not from_rate or not base_rate:
        return Decimal("1.0")  # fallback

    # from_currency -> GBP -> base_currency
    return (from_rate / base_rate).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)


def to_base_currency(
    amount: float,
    from_currency: str,
    base_currency: str = "GBP",
    on_date: Optional[date] = None,
) -> tuple[Decimal, Decimal, date]:
    """
    Returns (amount_in_base, rate_used, rate_date)
    """
    amt = Decimal(str(amount))
    rate = get_rate_to_base(from_currency, base_currency)
    converted = (amt * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return converted, rate, on_date or date.today()


def format_currency(amount, currency_code: str) -> str:
    """'£50,000.00' format"""
    symbol = CURRENCY_SYMBOLS.get(currency_code, "")
    try:
        val = float(amount)
        return f"{symbol}{val:,.2f}"
    except (ValueError, TypeError):
        return f"{symbol}0.00"