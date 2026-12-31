import runpy
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, mock_open

import pytest

import app
import drinklister as dl


def parse(text):
    return dl.extract_orders(dl.parse_discord_text(text))


def test_summary_does_not_label_thanks_as_needing_review():
    orders = parse("민: 아아 감사합니다!\n준: 라떼 특수요청")
    summary = dl.make_summary(orders)
    assert "민 1잔" in summary and "[확인:" not in summary
    assert "특수요청" in summary.split("[미확인 주문]")[1]


@pytest.mark.parametrize("label", ["qty=-2", "수량: .5", "qty " + "9" * 19])
def test_unknown_drink_with_invalid_labeled_count(label):
    (order,) = parse(f"민: 신메뉴 {label}")
    assert dl.is_unconfirmed_order(order) and label in order.note


@pytest.mark.parametrize("time", ["오전 9:30", "오후 3:20:10"])
def test_standalone_korean_time_does_not_split_header_body(time):
    messages = dl.parse_discord_text(f"민 — 오전 8:00\r\n라떼\r\n{time}\r\n픽업")
    assert messages == [dl.Message("민", f"라떼 {time} 픽업")]


def test_escaped_unpaired_surrogates_in_alias_config():
    path = Mock()
    path.open = mock_open(read_data=r'{"\ud800":["bad"],"tea":["\udfff","tea"]}')
    assert dl.load_menu_aliases(path) == {"tea": ["tea"]}


@pytest.mark.parametrize("token", ["-2번", "1.5", "9" * 19])
def test_malformed_shot_override_is_not_silently_discarded(token):
    _, copied = parse(f"민: 라떼 3잔\n준: 위와 동일 샷 {token} 추가")
    assert dl.is_unconfirmed_order(copied) and token in copied.note


def test_plain_order_with_pickup_time_is_not_a_discord_header():
    (order,) = parse("민: 라떼 - 12:30 픽업")
    assert order.user == "민" and "12:30" in order.note


def test_quantity_line_after_unnamed_drink():
    (order,) = parse("라떼\r\n수량: 3")
    assert order.quantity == 3


def test_web_alias_save_does_not_reuse_deleted_rows_widget_values(monkeypatch):
    class State(SimpleNamespace):
        def __contains__(self, key):
            return hasattr(self, key)

    st = MagicMock()
    st.session_state = State(menu_editor_rows=[
        {"menu": "tea", "aliases": ""},
        {"menu": "coffee", "aliases": "java"},
    ])
    st.columns.return_value = [MagicMock(), MagicMock()]
    st.button.side_effect = lambda label, **kw: label == "별칭 저장"
    widgets = {}
    st.text_input.side_effect = lambda label, key, value, **kw: widgets.setdefault(key, value)
    monkeypatch.setitem(sys.modules, "streamlit", st)
    module = sys.modules["drinklister"]
    save = Mock()
    monkeypatch.setattr(module, "save_menu_aliases", save)
    monkeypatch.setattr(module, "reload_menu_aliases", Mock())
    monkeypatch.setattr(module, "load_menu_aliases", lambda: {"coffee": ["java"]})
    runpy.run_path(app.__file__)
    runpy.run_path(app.__file__)
    assert [call.args[0] for call in save.call_args_list] == [{"coffee": ["java"]}] * 2
