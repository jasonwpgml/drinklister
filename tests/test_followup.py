import pytest

import drinklister as dl


@pytest.mark.parametrize(
    "token", ["-1", "1.5", ".5", "9" * 19],
    ids=["negative", "decimal", "leading-dot", "long"],
)
def test_invalid_bare_decaf_override_requires_review(token):
    _, copied = dl.extract_orders([
        dl.Message("민", "라떼 3잔 디카페인"),
        dl.Message("준", f"위와 동일 decaf {token}"),
    ])
    assert token in copied.note
    assert dl.is_unconfirmed_order(copied)


@pytest.mark.parametrize("suffix, expected", [("2", 2), ("2시 픽업", 1), ("4,500원", 1)])
def test_reference_decaf_count_boundaries(suffix, expected):
    _, copied = dl.extract_orders([
        dl.Message("민", "라떼 3잔"),
        dl.Message("준", f"위와 동일 디카페인 {suffix}"),
    ])
    assert copied.decaf_count == expected
    assert not dl.is_unconfirmed_order(copied)


@pytest.mark.parametrize("unit", ["병", "컵"])
def test_unknown_drink_with_invalid_quantity_is_kept_for_review(unit):
    (order,) = dl.extract_orders([dl.Message("민", f"신메뉴 -2{unit}")])
    assert dl.is_unconfirmed_order(order)
    assert f"-2{unit}" in order.note
