def apply_discount(total_cents: int, discount_cents: int) -> int:
    """Return the price in cents, with a minimum of zero."""
    return max(0, total_cents - discount_cents)
