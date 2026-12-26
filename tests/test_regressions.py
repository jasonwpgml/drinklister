import io
from unittest.mock import Mock

import pytest

import app
import drinklister as dl


def orders(text):
    return dl.extract_orders(dl.parse_discord_text(text))


def test_bom_crlf_headers():
    result = orders("\ufeff[오후 3:20] 가: 아아\r\n나 — 오후 3:21\r\n라떼")
    assert [o.user for o in result] == ["가", "나"]


def config_file(data):
    path = Mock()
    path.open.side_effect = lambda mode, encoding: io.TextIOWrapper(
        io.BytesIO(data), encoding=encoding
    )
    return path


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-8"])
def test_config_bom_and_malformed_entries(encoding):
    data = '{" ": ["bad"], " 차 ": [null, 3, " tea "]}'
    assert dl.load_menu_aliases(config_file(data.encode(encoding))) == {"차": ["tea"]}


def test_invalid_config_encoding_falls_back():
    assert dl.load_menu_aliases(config_file(bytes([255]))) == dl.DEFAULT_MENU_ALIASES


def test_second_menu_prefix_stays_with_second_menu():
    first, second = orders("가: 라떼 2잔, HOT L 디카페인 모카")
    assert (first.temperature, first.size, first.decaf_count) == ("ICE", "", 0)
    assert (second.temperature, second.size, second.decaf_count) == ("HOT", "L", 1)


@pytest.mark.parametrize("text", ["아아 샷 2개 추가", "아아 샷 2개 추가 한잔"])
def test_shots_are_not_drinks(text):
    (order,) = orders(text)
    assert order.quantity == 1
    assert order.options == "샷 2개 추가"
    assert not dl.is_unconfirmed_order(order)


@pytest.mark.parametrize("label", ["수량: 3", "QTY=3", "수량: 3잔"])
def test_explicit_quantity_is_not_a_note(label):
    (order,) = orders("가: 아아 " + label)
    assert order.quantity == 3 and not dl.is_unconfirmed_order(order)


def test_quantity_colon_in_discord_body():
    (order,) = orders("가 — 오후 1:00\n라떼 수량: 2")
    assert (order.user, order.quantity) == ("가", 2)


@pytest.mark.parametrize("suffix", ["한 잔만", "1잔은", "1잔만"])
def test_partial_shot_is_confirmed(suffix):
    (order,) = orders("아아 2잔 " + suffix + " 샷추가")
    assert order.options == "1잔만 샷 추가"
    assert not dl.is_unconfirmed_order(order)


@pytest.mark.parametrize("text", ["아아 해주세요", "라떼 부탁드려요", "모카 부탁합니다"])
def test_polite_endings(text):
    (order,) = orders(text)
    assert not dl.is_unconfirmed_order(order)


def test_unknown_note_survives_thanks_and_reference():
    result = orders("가: 아아 특수옵션 감사합니다\n나: 위와 동일")
    assert all(dl.is_unconfirmed_order(o) for o in result)
    assert "미확인 총 2잔" in dl.make_summary(result)


def test_reference_preserves_uncertainty_without_thanks():
    result = orders("가: 라떼 특수옵션\n나: 위와 동일")
    assert all(dl.is_unconfirmed_order(o) for o in result)


def test_reference_quantity_and_duplicate_option():
    _, copied = orders("가: 라떼 2잔 디카페인 샷추가\n나: 위와 동일 1잔 샷추가")
    assert copied.decaf_count == copied.quantity == 1
    assert copied.options == "샷 추가"


def test_reference_prefers_full_name():
    result = orders("민수: 모카\n민: 아아\n나: 민수랑 같은 거")
    assert result[-1].menu == result[0].menu


@pytest.mark.parametrize("unit", ["병", "컵"])
def test_unknown_drink_with_supported_unit(unit):
    (order,) = orders("가: 신메뉴 두" + unit)
    assert order.quantity == 2 and dl.is_unconfirmed_order(order)


@pytest.mark.parametrize("token", ["-2잔", "1.5잔", "9" * 5000 + "잔"], ids=["negative", "fraction", "oversized"])
def test_invalid_count_requires_review(token):
    (order,) = orders("아아 " + token)
    assert order.quantity == 1 and dl.is_unconfirmed_order(order)
    assert token in order.note


def test_price_is_not_decaf_count():
    (order,) = orders("라떼 디카페인 4500원")
    assert order.decaf_count == 1
    assert "4500원" in order.note


def test_decaf_korean_count():
    (order,) = orders("라떼 디카페인 두잔")
    assert order.decaf_count == order.quantity == 2


def test_alias_whitespace():
    (order,) = orders("바닐라   라떼")
    assert order.menu == "바닐라빈라떼" and not order.note


def test_alias_does_not_supply_size_or_temperature(monkeypatch):
    monkeypatch.setattr(dl, "ALIAS_INDEX", [("SHOT S", "커피")])
    (order,) = orders("SHOT S")
    assert (order.temperature, order.size) == ("ICE", "")


def test_empty_bom_resets_summary(monkeypatch):
    monkeypatch.setattr(app.st, "session_state", Mock())
    assert app.analyze_text("\ufeff\r\n") == (0, [])
    assert app.st.session_state.summary == "추출된 주문이 없습니다."


def test_desktop_copy_uses_tk_root():
    gui = object.__new__(dl.OrderExtractorApp)
    gui._root = Mock()
    gui.summary_text = Mock()
    gui.summary_text.get.return_value = "요약\n"
    gui.status_var = Mock()
    gui.copy_summary()
    gui._root.clipboard_append.assert_called_once_with("요약")

def test_partial_shot_does_not_replace_total():
    (order,) = orders("아아 수량 3, 1잔만 샷추가")
    assert order.quantity == 3


def test_price_comma_does_not_split_orders():
    first, second = orders("라떼 4,500원 모카")
    assert "500원" in first.note
    assert not second.note


def test_large_count_is_not_partial_shot():
    (order,) = orders("라떼 11잔은 샷추가")
    assert order.options == "샷 추가"


def test_temperature_word_inside_note_is_preserved():
    (order,) = orders("라떼 photo service")
    assert order.temperature == "ICE" and order.note == "photo service"


def test_decaf_numeric_override():
    (order,) = orders("라떼 3잔 디카페인 2")
    assert order.decaf_count == 2


def test_unsupported_reference_requires_review():
    (order,) = orders("가: 위와 동일")
    assert dl.is_unconfirmed_order(order)
