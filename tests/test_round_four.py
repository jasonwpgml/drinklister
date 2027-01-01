import runpy
import sys
from pathlib import Path
from unittest.mock import MagicMock, Mock, mock_open

import pytest

import drinklister as dl


def parse(text):
    return dl.extract_orders(dl.parse_discord_text(text))


def test_unencodable_alias_does_not_truncate_existing_config():
    path = Mock()
    path.open = mock_open()
    path.open.return_value.write.side_effect = lambda chunk: len(chunk.encode("utf-8"))
    with pytest.raises(UnicodeEncodeError):
        dl.save_menu_aliases({"tea": ["\ud800"]}, path)
    path.open.assert_not_called()


@pytest.mark.parametrize("prefix", ["민:", "[오후 2:00] 민:"])
def test_quantity_continuation_after_inline_order(prefix):
    first, second = parse(f"{prefix} 라떼\r\nQTY: 3\r\n준: 모카")
    assert (first.user, first.quantity, first.note) == ("민", 3, "")
    assert second.user == "준"


def test_pickup_time_with_text_stays_in_discord_body():
    messages = dl.parse_discord_text("민 — 오후 1:00\n라떼\n오후 2:30 픽업")
    assert messages == [dl.Message("민", "라떼 오후 2:30 픽업")]


@pytest.mark.parametrize("token", ["0개", "００번"])
def test_zero_shots_require_review_on_direct_and_reference_orders(token):
    first, _, copied = parse(
        f"민: 라떼 샷 {token} 추가\n준: 모카 2잔\n진: 위와 동일 샷 {token} 추가"
    )
    for order in (first, copied):
        assert dl.is_unconfirmed_order(order) and token in order.note
        assert "샷 0개 추가" not in order.options


def test_menu_in_referenced_display_name_is_not_a_new_drink():
    first, copied = parse("라떼팬: 모카 2잔\n준: 라떼팬이랑 같은 거")
    assert (copied.menu, copied.quantity, copied.note) == (first.menu, 2, "참조 주문")


def test_reference_keyword_is_not_a_display_name():
    _, previous, copied = parse("동: 모카\n민: 라떼 2잔\n준: 위와 동일")
    assert (copied.menu, copied.quantity) == (previous.menu, 2)


def test_web_save_preserves_comma_in_unchanged_json_alias(monkeypatch):
    aliases = {"tea": ["tea, iced", "tea latte"]}
    st = MagicMock()
    st.columns.return_value = [MagicMock(), MagicMock()]
    st.button.side_effect = lambda label, **kw: label == "별칭 저장"
    st.text_input.side_effect = lambda label, value, **kw: value
    monkeypatch.setitem(sys.modules, "streamlit", st)
    module = sys.modules["drinklister"]
    save = Mock()
    monkeypatch.setattr(module, "save_menu_aliases", save)
    monkeypatch.setattr(module, "reload_menu_aliases", Mock())
    monkeypatch.setattr(module, "load_menu_aliases", lambda: aliases)
    runpy.run_path(str(Path(dl.__file__).with_name("app.py")))
    save.assert_called_once_with(aliases)


def test_leading_decimal_point_survives_in_review_note():
    (order,) = parse("민: 라떼 .5잔")
    assert dl.is_unconfirmed_order(order) and order.note == ".5잔"


@pytest.fixture
def desktop_editor(monkeypatch):
    aliases = {"tea": ["tea, iced", "tea latte"]}
    monkeypatch.setattr(dl, "MENU_ALIASES", aliases)
    monkeypatch.setattr(dl, "tk", Mock())
    monkeypatch.setattr(dl, "ttk", Mock())
    monkeypatch.setattr(dl, "messagebox", Mock())
    tree = dl.ttk.Treeview.return_value
    tree.insert.return_value = "row1"
    tree.get_children.return_value = ["row1"]
    tree.item.return_value = ("tea", "tea, iced, tea latte")
    save = Mock()
    monkeypatch.setattr(dl, "save_menu_aliases", save)
    monkeypatch.setattr(dl, "reload_menu_aliases", Mock())
    dl.OrderExtractorApp.open_menu_config_window(Mock())
    button = next(call for call in dl.ttk.Button.call_args_list if call.kwargs["text"] == "저장")
    return button.kwargs["command"], save, dl.tk.Toplevel.return_value


def test_desktop_save_preserves_comma_in_unchanged_json_alias(desktop_editor):
    submit, save, window = desktop_editor
    submit()
    save.assert_called_once_with({"tea": ["tea, iced", "tea latte"]})
    window.destroy.assert_called_once()


def test_failed_desktop_save_keeps_edits_for_retry(desktop_editor):
    submit, save, window = desktop_editor
    save.side_effect = PermissionError()
    submit()
    window.destroy.assert_not_called()
    dl.messagebox.showerror.assert_called_once()


def test_csv_dialog_failure_is_reported_without_writing(monkeypatch):
    gui = Mock(orders=parse("민: 라떼"))
    monkeypatch.setattr(dl, "tk", Mock(TclError=RuntimeError))
    monkeypatch.setattr(dl, "messagebox", Mock())
    monkeypatch.setattr(dl, "filedialog", Mock())
    dl.filedialog.asksaveasfilename.side_effect = RuntimeError("dialog unavailable")
    dl.OrderExtractorApp.save_csv(gui)
    dl.messagebox.showerror.assert_called_once()
    gui._write_csv.assert_not_called()
    gui.status_var.set.assert_not_called()
