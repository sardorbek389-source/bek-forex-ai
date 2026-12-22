from app.storage import SignalStore


def test_subscriptions_are_per_chat_symbol_and_horizon(tmp_path):
    store = SignalStore(str(tmp_path / "signals.sqlite3"))
    store.subscribe(10, "XAU/USD", "5m")
    store.subscribe(10, "EUR/USD", "15m")
    store.subscribe(11, "XAU/USD", "5m")
    assert store.subscriptions() == [
        (10, "EUR/USD", "15m"),
        (10, "XAU/USD", "5m"),
        (11, "XAU/USD", "5m"),
    ]
    assert store.subscribers() == [10, 11]
    store.unsubscribe(10, "XAU/USD", "5m")
    assert store.subscriptions() == [
        (10, "EUR/USD", "15m"),
        (11, "XAU/USD", "5m"),
    ]
    store.unsubscribe(10)
    assert store.subscribers() == [11]



def test_first_private_operator_owns_bot_and_cannot_be_replaced(tmp_path):
    path = str(tmp_path / "owner.sqlite3")
    store = SignalStore(path)
    assert store.claim_owner(101) is True
    assert store.is_owner(101) is True
    assert store.claim_owner(202) is False
    assert store.is_owner(202) is False

    restarted_store = SignalStore(path)
    assert restarted_store.claim_owner(101) is True
    assert restarted_store.claim_owner(202) is False
