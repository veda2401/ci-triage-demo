from pricing import apply_discount


def test_regular_discount():
    assert apply_discount(1000, 200) == 800


def test_discount_cannot_make_price_negative():
    assert apply_discount(500, 700) == 0
