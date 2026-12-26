import csv
import io
import runpy
import sys
from unittest.mock import MagicMock, Mock, mock_open

import pytest

import app
import drinklister as dl


def parse(text):
    return dl.extract_orders(dl.parse_discord_text(text))


@pytest.mark.parametrize("label", ["수량", "QTY"])
def test_quantity_on_own_line_in_header_body(label):
    (order,) = parse(f"민 — 오후 3:21\n라떼\n{label}: 3")
    assert (order.user, order.quantity, order.note) == ("민", 3, "")


def test_unknown_labeled_drink_is_not_dropped():
    (order,) = parse("민: 신메뉴 qty=3")
    assert order.quantity == 3 and dl.is_unconfirmed_order(order)


def test_invalid_quantity_line_kept_in_discord_body():
    (order,) = parse("민 — 오후 3:21\n라떼\n수량: -2")
    assert order.user == "민" and "-2" in order.note


@pytest.mark.parametrize("token", ["0잔", "수량=00", "０컵"])
def test_zero_never_adds_a_confirmed_drink(token):
    result = parse("민: 라떼 " + token)
    assert token in result[0].note
    assert "총 0잔 / 주문자 0명" in dl.make_summary(result)


@pytest.mark.parametrize("token", ["-2잔", "1.5잔", "0잔", "9" * 5000 + "컵"],
                         ids=["negative", "fraction", "zero", "oversized"])
def test_invalid_reference_count_stays_for_review(token):
    first, copied = parse(f"민: 라떼 3잔\n준: 위와 동일 {token}")
    assert copied.quantity == first.quantity
    assert token in copied.note and dl.is_unconfirmed_order(copied)


@pytest.mark.parametrize("suffix", ["노 아이스", "라이트 아이스", "엑스트라 아이스"])
def test_ice_option_is_consumed_before_temperature(suffix):
    (order,) = parse("라떼 " + suffix)
    assert order.options.startswith("얼음 ") and not order.note


def test_shot_count_is_not_decaf_count():
    (order,) = parse("라떼 샷 3개 추가 디카페인")
    assert order.quantity == order.decaf_count == 1


def test_partial_shot_does_not_change_decaf_total():
    (order,) = parse("라떼 3잔 디카페인 1잔만 샷추가")
    assert order.quantity == order.decaf_count == 3


def test_bare_decaf_override_is_not_a_note():
    (order,) = parse("라떼 3잔 디카페인 2")
    assert (order.quantity, order.decaf_count, order.note) == (3, 2, "")


def test_pickup_time_is_not_a_decaf_override():
    (order,) = parse("라떼 디카페인 2시 픽업")
    assert order.decaf_count == 1 and order.note == "2시 픽업"


def test_labeled_total_takes_priority_over_decaf_subset():
    (order,) = parse("라떼 수량: 3 디카페인 2잔")
    assert (order.quantity, order.decaf_count, order.note) == (3, 2, "")


def test_korean_hot_modifier_is_not_a_note():
    (order,) = parse("따뜻한 라떼 두잔")
    assert (order.temperature, order.quantity, order.note) == ("HOT", 2, "")


def test_menu_with_trailing_separator(monkeypatch):
    monkeypatch.setattr(dl, "ALIAS_INDEX", [("커피+", "커피 플러스")])
    (order,) = parse("민: 커피+")
    assert order.menu == "커피 플러스" and not order.note


def test_impossible_decaf_split_needs_review():
    (order,) = parse("라떼 2잔 디카페인 3잔")
    assert dl.is_unconfirmed_order(order)
    assert "3잔" in order.note


def test_csv_round_trip_preserves_cr_and_embedded_quotes():
    (order,) = parse("민: 라떼")
    order.source = '한글, "메모"\r다음\n끝'
    data = app.build_csv_bytes([order])
    assert data.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    assert len(rows) == 1 and rows[0]["원문"] == order.source


def test_web_clear_resets_widget_and_analysis_on_repeated_use(monkeypatch):
    state = Mock()
    monkeypatch.setattr(app.st, "session_state", state)
    for text in ("민: 라떼\n준: 아아", "준: 모카"):
        state.input_text = text
        app.analyze_text(text)
        assert state.message_count == len(text.splitlines())
        state.input_text = "edited draft"
        app.clear_input()
        assert state.input_text == "" and state.orders == []
        assert state.message_count == 0 and state.summary == "추출된 주문이 없습니다."


def test_web_clear_is_bound_to_actual_input_widget(monkeypatch):
    st = MagicMock()
    st.columns.return_value = [MagicMock(), MagicMock()]
    st.button.return_value = False
    monkeypatch.setitem(sys.modules, "streamlit", st)
    monkeypatch.setattr(sys.modules["drinklister"], "load_menu_aliases", lambda: {})
    runpy.run_path(app.__file__)
    key = st.text_area.call_args.kwargs["key"]
    callback = next(call.kwargs["on_click"] for call in st.button.call_args_list
                    if call.args[0] == "입력 지우기")
    setattr(st.session_state, key, "new draft")
    callback()
    assert getattr(st.session_state, key) == ""


def test_web_analysis_with_no_drinks_replaces_previous_results(monkeypatch):
    state = Mock()
    monkeypatch.setattr(app.st, "session_state", state)
    app.analyze_text("민: 라떼")
    assert app.analyze_text("민: 안녕하세요") == (1, [])
    assert state.message_count == 1 and state.orders == []
    assert state.summary == "추출된 주문이 없습니다."


def test_deep_config_falls_back_and_closes():
    path = Mock()
    handle = io.StringIO("[" * 5000 + "]" * 5000)
    path.open.return_value = handle
    assert dl.load_menu_aliases(path) == dl.DEFAULT_MENU_ALIASES
    assert handle.closed


@pytest.mark.parametrize("interrupt", [EOFError, KeyboardInterrupt])
def test_console_abort_does_not_save_or_report_success(monkeypatch, capsys, interrupt):
    save = Mock()
    monkeypatch.setattr(dl, "save_menu_aliases", save)
    monkeypatch.setattr(dl, "parse_args", lambda: Mock(configure=True))
    monkeypatch.setattr("builtins.input", Mock(side_effect=["새메뉴=별칭", interrupt]))
    dl.main()
    save.assert_not_called()
    assert "설정 저장 완료" not in capsys.readouterr().out


def test_csv_write_failure_closes_file_and_reports_error(monkeypatch):
    gui = object.__new__(dl.OrderExtractorApp)
    gui.orders = parse("민: 라떼")
    gui.status_var = Mock()
    dialog = Mock()
    monkeypatch.setattr(dl, "filedialog", Mock())
    monkeypatch.setattr(dl, "messagebox", dialog)
    opener = mock_open()
    opener.return_value.write.side_effect = OSError("disk full")
    monkeypatch.setattr("builtins.open", opener)
    gui.save_csv()
    opener.return_value.__exit__.assert_called_once()
    dialog.showerror.assert_called_once()
    gui.status_var.set.assert_not_called()


def test_clipboard_busy_reports_failure(monkeypatch):
    gui = object.__new__(dl.OrderExtractorApp)
    gui._root = Mock()
    gui.summary_text = Mock()
    gui.summary_text.get.return_value = "요약"
    gui.status_var = Mock()
    monkeypatch.setattr(dl, "tk", Mock(TclError=RuntimeError))
    monkeypatch.setattr(dl, "messagebox", Mock())
    gui._root.clipboard_clear.side_effect = RuntimeError("busy")
    gui.copy_summary()
    dl.messagebox.showerror.assert_called_once()
    gui._root.clipboard_append.assert_not_called()
    gui.status_var.set.assert_not_called()
