import drinklister as dl


def test_and_separator_keeps_both_drinks_in_summary():
    orders = dl.extract_orders(dl.parse_discord_text("민: 라떼 2잔 및 HOT 모카 3잔"))
    assert [(o.quantity, o.temperature, o.note) for o in orders] == [
        (2, "ICE", ""), (3, "HOT", "")
    ]
    assert "총 5잔" in dl.make_summary(orders)


def test_and_separator_preserves_unknown_note():
    first, second = dl.extract_orders(dl.parse_discord_text("민: 라떼 요청사항 및 모카"))
    assert first.note == "요청사항" and dl.is_unconfirmed_order(first)
    assert not dl.is_unconfirmed_order(second)
