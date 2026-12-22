import time

from hq import outbox


def test_publish_is_idempotent(tmp_path):
    path = tmp_path / "events.sqlite3"
    first = outbox.publish("sale.reconciled", "mintmogul", {"amount": 12.5}, "sale:42", path)
    second = outbox.publish("sale.reconciled", "mintmogul", {"amount": 99}, "sale:42", path)
    assert first == second
    assert outbox.stats(path)["pending"] == 1


def test_claim_ack_and_stale_lease(tmp_path):
    path = tmp_path / "events.sqlite3"
    event_id = outbox.publish("demand.observed", "midas", {"sku": "A"}, "midas:A", path)
    claimed = outbox.claim(path=path, lease_seconds=5)
    assert len(claimed) == 1 and claimed[0]["id"] == event_id
    assert claimed[0]["payload"] == {"sku": "A"}
    assert outbox.claim(path=path) == []
    assert outbox.ack(event_id, claimed[0]["lease_token"], path)
    assert outbox.stats(path)["delivered"] == 1


def test_expired_lease_can_be_reclaimed(tmp_path):
    path = tmp_path / "events.sqlite3"
    event_id = outbox.publish("order.created", "mintmogul", {}, "order:1", path)
    first = outbox.claim(path=path, lease_seconds=5)[0]
    con = outbox._connect(path)
    try:
        con.execute("UPDATE event_outbox SET lease_until=? WHERE id=?", (time.time() - 1, event_id))
    finally:
        con.close()
    second = outbox.claim(path=path)[0]
    assert second["id"] == event_id
    assert second["lease_token"] != first["lease_token"]
    assert not outbox.ack(event_id, first["lease_token"], path)
    assert outbox.ack(event_id, second["lease_token"], path)


def test_failure_retries_then_dead_letters(tmp_path):
    path = tmp_path / "events.sqlite3"
    event_id = outbox.publish("sale.reconciled", "midas", {}, "sale:9", path)
    first = outbox.claim(path=path)[0]
    assert outbox.fail(event_id, first["lease_token"], "temporary", max_attempts=2, path=path)
    con = outbox._connect(path)
    try:
        con.execute("UPDATE event_outbox SET available_at=0 WHERE id=?", (event_id,))
    finally:
        con.close()
    second = outbox.claim(path=path)[0]
    assert outbox.fail(event_id, second["lease_token"], "still broken", max_attempts=2, path=path)
    assert outbox.stats(path)["dead"] == 1
