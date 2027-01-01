from unittest.mock import Mock

import pytest

import drinklister as dl


def parse(text):
    return dl.extract_orders(dl.parse_discord_text(text))


@pytest.mark.parametrize(
    "header",
    [
        "Jason — Today at 3:20 PM",
        "Jason — Yesterday at 11:05 AM",
        "Jason — 07/16/2026 3:20 PM",
        "Jason — 7/16/26, 3:20 PM",
        "Jason — 2026년 7월 16일 오후 3:20",
    ],
)
def test_english_and_long_date_discord_headers_keep_the_user(header):
    messages = dl.parse_discord_text(f"{header}\r\n라떼 2잔\r\n준 — 오후 3:21\r\n모카")
    assert messages == [dl.Message("Jason", "라떼 2잔"), dl.Message("준", "모카")]


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\x85", "\x0b", "\x0c"])
def test_unicode_line_breaks_separate_messages(separator):
    first, second = parse(f"민: 라떼 2잔{separator}준: 모카")
    assert (first.user, first.menu, first.quantity, first.note) == ("민", "카페라떼", 2, "")
    assert (second.user, second.menu, second.note) == ("준", "모카라떼", "")


@pytest.mark.parametrize("invisible", ["\u200b", "\ufeff", "\u2060", "\x00"])
def test_invisible_characters_do_not_become_review_notes(invisible):
    (order,) = parse(f"민: 라{invisible}떼{invisible} 2잔{invisible}")
    assert (order.user, order.menu, order.quantity, order.note) == ("민", "카페라떼", 2, "")
    assert not dl.is_unconfirmed_order(order)
    assert invisible not in order.source


def test_reference_keyword_inside_longer_name_still_uses_previous_order():
    # "동일" must not select the user "동" even when another name is also present.
    _, previous, copied = parse("동: 모카\n민: 라떼 2잔\n준: 민이랑 동일")
    assert (copied.menu, copied.quantity, copied.note) == (previous.menu, 2, "참조 주문")


def test_console_configure_reports_unwritable_config(monkeypatch, tmp_path, capsys):
    # A directory at the config path makes the save fail with OSError on every OS.
    monkeypatch.setattr(dl, "CONFIG_PATH", tmp_path)
    monkeypatch.setattr(dl, "parse_args", lambda: Mock(configure=True, show_config=False))
    monkeypatch.setattr("builtins.input", Mock(side_effect=["tea=tea", ""]))
    with pytest.raises(SystemExit) as exit_info:
        dl.main()
    assert exit_info.value.code == 1
    assert "설정을 저장하지 못했습니다" in capsys.readouterr().out


def test_display_name_containing_reference_keyword_is_still_found():
    first, _, copied = parse("동일이: 모카 3잔\n민: 라떼\n준: 동일이랑 같은 거")
    assert (copied.user, copied.menu, copied.quantity) == ("준", first.menu, 3)
