import csv
import io
import sys
from unittest.mock import Mock

import pytest

import app
import drinklister as dl


def parse(text):
    return dl.extract_orders(dl.parse_discord_text(text))


def brief(order):
    return (order.user, order.menu, order.temperature, order.size, order.quantity)


# --- 여러 줄 메시지 ---------------------------------------------------------

def test_line_break_keeps_modifiers_with_the_drink_on_the_same_line():
    first, second = parse("민 — 오후 3:21\n라떼 2잔\nHOT 모카 L 3잔")
    assert brief(first) == ("민", "카페라떼", "ICE", "", 2)
    assert brief(second) == ("민", "모카라떼", "HOT", "L", 3)
    assert not dl.is_unconfirmed_order(first) and not dl.is_unconfirmed_order(second)


def test_line_break_positions_do_not_change_message_text():
    (message,) = dl.parse_discord_text("민 — 오후 3:21\r\n라떼 2잔\r\n\r\nHOT 모카")
    assert message == dl.Message("민", "라떼 2잔 HOT 모카")
    assert [message.text[position] for position in message.breaks] == [" "]
    assert message.text[: message.breaks[0]] == "라떼 2잔"


def test_trailing_lines_stay_with_previous_drink():
    first, second = parse("민 — 오후 3:21\n라떼\n2잔\n샷추가\n모카\n1잔")
    assert (first.quantity, first.options) == (2, "샷 추가")
    assert (second.menu, second.quantity, second.options) == ("모카라떼", 1, "")


def test_separator_after_line_break_still_wins():
    first, second = parse("민 — 오후 3:21\n라떼 2잔\n샷추가, HOT 모카")
    assert (first.temperature, first.options) == ("ICE", "샷 추가")
    assert (second.temperature, second.options) == ("HOT", "")


@pytest.mark.parametrize("header", ["[오후 3:20] 가: ", "가: "])
def test_continuation_line_after_inline_message_keeps_user(header):
    result = parse(header + "라떼 2잔\r\nHOT 모카 L 1잔\r\n나: 아아")
    assert [brief(order) for order in result] == [
        ("가", "카페라떼", "ICE", "", 2),
        ("가", "모카라떼", "HOT", "L", 1),
        ("나", "아이스 아메리카노", "ICE", "", 1),
    ]


@pytest.mark.parametrize("line, quantity, options", [
    ("수량: 3", 3, ""),
    ("qty: 2", 2, ""),
    ("얼음 적게", 1, "얼음 적게"),
])
def test_modifier_line_after_inline_message_is_not_dropped(line, quantity, options):
    (order,) = parse("가: 라떼\n" + line)
    assert (order.user, order.quantity, order.options) == ("가", quantity, options)
    assert not dl.is_unconfirmed_order(order)


def test_bracket_header_with_body_on_next_line():
    messages = dl.parse_discord_text("[오후 3:20] 제이슨:\n아아 2잔\n[오후 3:21] 민수: 라떼")
    assert messages == [dl.Message("제이슨", "아아 2잔"), dl.Message("민수", "라떼")]


def test_single_line_inline_messages_are_unchanged():
    messages = dl.parse_discord_text("[오후 3:20] 가:  아아 2잔 \n나: 라떼")
    assert messages == [dl.Message("가", "아아 2잔"), dl.Message("나", "라떼")]
    assert all(message.breaks == () for message in messages)


# --- 옵션/온도 ---------------------------------------------------------------

@pytest.mark.parametrize("marker", ["하나만", "하난", "하나는"])
def test_one_of_many_shot_is_not_applied_to_every_drink(marker):
    (order,) = parse(f"가: 아아 2잔 {marker} 샷추가")
    assert (order.quantity, order.options) == (2, "1잔만 샷 추가")
    assert not dl.is_unconfirmed_order(order)


@pytest.mark.parametrize("word", ["뜨거운", "따듯한", "따뜻한", "뜨겁게"])
def test_hot_adjective_forms(word):
    (order,) = parse(f"가: {word} 아메리카노")
    assert (order.temperature, order.note) == ("HOT", "")


@pytest.mark.parametrize("text, quantity", [
    ("라떼로 부탁드립니다", 1),
    ("라떼 아이스로 2잔", 2),
    ("라떼 톨로", 1),
])
def test_leftover_direction_particle_is_not_a_note(text, quantity):
    (order,) = parse("가: " + text)
    assert (order.quantity, order.note) == (quantity, "")
    assert not dl.is_unconfirmed_order(order)


def test_word_starting_with_particle_syllable_is_still_a_note():
    (order,) = parse("가: 라떼 로제")
    assert order.note == "로제" and dl.is_unconfirmed_order(order)


# --- 참조 주문 ---------------------------------------------------------------

@pytest.mark.parametrize("text", ["저도 같은걸로요", "같은 걸로 부탁드려요", "같은 것으로"])
def test_same_thing_object_forms_are_references(text):
    _, copied = parse("가: 핫 라떼 2잔\n나: " + text)
    assert brief(copied) == ("나", "카페라떼", "HOT", "", 2)
    assert not dl.is_unconfirmed_order(copied)


@pytest.mark.parametrize("suffix, temperature, size", [
    ("", "ICE", "S"),
    (" 핫으로", "HOT", "S"),
    (" 따뜻하게 라지로", "HOT", "L"),
    (" 노 아이스", "ICE", "S"),
])
def test_reference_temperature_and_size_override(suffix, temperature, size):
    _, copied = parse("가: 라떼 S\n나: 가랑 같은 거" + suffix)
    assert (copied.menu, copied.temperature, copied.size) == ("카페라떼", temperature, size)
    assert not dl.is_unconfirmed_order(copied)


def test_reference_can_switch_hot_order_to_iced():
    _, copied = parse("가: 핫 라떼\n나: 위와 동일 아이스로")
    assert copied.temperature == "ICE"


def test_reference_user_name_is_not_read_as_size_or_temperature():
    _, _, copied = parse("T: 라떼 S\n핫: 모카\n나: T랑 같은 거")
    assert (copied.menu, copied.temperature, copied.size) == ("카페라떼", "ICE", "S")


def test_reference_to_always_iced_menu_stays_iced():
    _, copied = parse("가: 아아\n나: 가랑 같은 거 핫으로")
    assert (copied.menu, copied.temperature) == ("아이스 아메리카노", "ICE")


# --- 설정/내보내기 ------------------------------------------------------------

def test_failed_alias_save_keeps_existing_config(tmp_path):
    config = tmp_path / "menu_aliases.json"
    dl.save_menu_aliases({"차": ["tea"]}, config)
    before = config.read_bytes()
    with pytest.raises(UnicodeEncodeError):
        dl.save_menu_aliases({"커피": ["\ud800"]}, config)
    assert config.read_bytes() == before
    assert dl.load_menu_aliases(config) == {"차": ["tea"]}


def test_alias_save_round_trip_is_utf8_json(tmp_path):
    config = tmp_path / "menu_aliases.json"
    dl.save_menu_aliases({"커피☕": ["coffee", "커피"]}, config)
    assert "커피☕".encode("utf-8") in config.read_bytes()
    assert config.read_text(encoding="utf-8").endswith("}\n")
    assert dl.load_menu_aliases(config) == {"커피☕": ["coffee", "커피"]}


def test_web_csv_survives_unpaired_surrogate():
    (order,) = parse("민: 라떼")
    order.source = "민: 라떼 \ud83d"
    data = app.build_csv_bytes([order])
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    assert rows[0]["주문자"] == "민" and rows[0]["원문"] == "민: 라떼 ?"


def test_desktop_csv_survives_unpaired_surrogate(tmp_path):
    gui = object.__new__(dl.OrderExtractorApp)
    gui.orders = parse("민: 라떼")
    gui.orders[0].note = "메모 \udfff"
    target = tmp_path / "한글 폴더" / "drink orders.csv"
    target.parent.mkdir()
    gui._write_csv(str(target))
    with target.open(encoding="utf-8-sig", newline="") as handle:
        (row,) = list(csv.DictReader(handle))
    assert row["메뉴"] == "카페라떼" and row["확인/비고"] == "메모 ?"


def test_show_config_with_legacy_codepage_output(monkeypatch):
    monkeypatch.setattr(dl, "MENU_ALIASES", dl.MENU_ALIASES)
    monkeypatch.setattr(dl, "ALIAS_INDEX", dl.ALIAS_INDEX)
    monkeypatch.setattr(dl, "load_menu_aliases", lambda: {"커피😀": ["café"]})
    monkeypatch.setattr(dl, "parse_args", lambda: Mock(configure=False, show_config=True))
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp949"))
    dl.main()
    sys.stdout.flush()
    assert "- 커피?: caf?" in raw.getvalue().decode("cp949")
