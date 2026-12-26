from unittest.mock import Mock

import pytest

import drinklister as dl


def parse(text):
    return dl.extract_orders(dl.parse_discord_text(text))


def test_korean_shot_count_does_not_override_drinks():
    first, copied = parse("민: 라떼 샷 두 개 추가 3잔\n준: 위와 동일 샷 두개 추가")
    for order in (first, copied):
        assert (order.quantity, order.options) == (3, "샷 2개 추가")
        assert not dl.is_unconfirmed_order(order)


@pytest.mark.parametrize("token", ["-1", "1.1"])
def test_invalid_partial_shot_preserves_number(token):
    (order,) = parse(f"라떼 2잔 {token}잔만 샷추가")
    assert token + "잔" in order.note and dl.is_unconfirmed_order(order)
    assert "1잔만" not in order.options


def test_reference_zero_decaf_is_not_silently_inherited():
    _, copied = parse("민: 라떼 3잔 디카페인\n준: 위와 동일 디카페인 0")
    assert "디카페인 0" in copied.note and dl.is_unconfirmed_order(copied)


def test_inaccessible_alias_path_falls_back():
    path = Mock()
    path.exists.side_effect = path.open.side_effect = PermissionError()
    assert dl.load_menu_aliases(path) == dl.DEFAULT_MENU_ALIASES
