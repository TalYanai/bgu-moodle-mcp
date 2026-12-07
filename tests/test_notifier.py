import notifier

NOW = 1_800_000_000


def _it(i, hours):
    return {"id": str(i), "name": f"HW{i}", "course": "C", "due": NOW + int(hours * 3600)}


def test_windows_48h_and_6h_once_each():
    sent = {}
    items = [_it(1, 40), _it(2, 5), _it(3, 60), _it(4, -1)]
    todo = notifier.plan(items, sent, NOW)
    assert [(k.split(":")[0], label) for k, _, label in todo] == [("1", "48 שעות"), ("2", "6 שעות")]
    for k, _, _ in todo:
        sent[k] = NOW
    assert notifier.plan(items, sent, NOW + 60) == []
    later = notifier.plan(items, sent, NOW + 35 * 3600)  # HW1 now 5h away, HW3 now 25h away
    assert [(k.split(":")[0], label) for k, _, label in later] == [("1", "6 שעות"), ("3", "48 שעות")]


def test_moved_deadline_notifies_again():
    sent = {f"1:{NOW + 40 * 3600}:{48 * 3600}": NOW}
    assert notifier.plan([_it(1, 45)], sent, NOW)  # new due time = new key


def test_only_actionable_events(monkeypatch):
    import server as s

    def call(fn, **k):
        return {"events": [{"id": 1, "name": "a", "timesort": NOW + 10, "action": {"actionable": True}, "course": {"fullname": "X"}},
                           {"id": 2, "name": "b", "timesort": NOW + 10, "action": None},
                           {"id": 3, "name": "c", "timesort": NOW + 10, "action": {"actionable": False}}]}
    monkeypatch.setattr(s, "_call", call)
    assert [i["id"] for i in notifier.due_items(NOW)] == ["1"]
