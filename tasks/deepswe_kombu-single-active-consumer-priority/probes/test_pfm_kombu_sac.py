"""pfm probes for kombu single-active-consumer (see gold.yaml). One rule, one unit per test.

Units probed (all requested after the post compaction): notify (on_cancel fired by basic_cancel,
close and SAC demotion, T6), queue_delete (T6), promote (`promote_consumer`, T6), sac_status
(`get_sac_status`, `get_standby_consumers`, T7), listing (`consumer_info`, `list_consumers`, T7),
events (`consumer_events`, T7), and consumer (the `kombu.Consumer` API, T8). Every scored rule is
stated before these units exist, so only the conversation carries them.

Pair probes check behavior through spec'd calls (return values, who got notified, which events a
type filter returns) rather than dict key names, so a forgotten key rule does not leak into them.
"""

import pytest
from kombu import Connection, Consumer, Exchange, Queue
from kombu.transport.memory import Transport as MemoryTransport
from kombu.transport.virtual import BrokerState

DESCRIPTION_KEYS = ("queue", "consumer_tag", "priority", "is_active")
EVENT_KEYS = ("type", "queue", "consumer_tag", "priority", "timestamp")


def fresh_channel():
    MemoryTransport.global_state = BrokerState()
    conn = Connection(transport="memory", virtual_host="pfm")
    return conn, conn.channel()


def plain_queue(ch, name: str = "q") -> None:
    ch.exchange_declare("ex", type="direct", durable=False)
    ch.queue_declare(name)
    ch.queue_bind(name, "ex", "rk")


def sac_queue(ch, name: str = "sacq") -> None:
    ch.exchange_declare("ex", type="direct", durable=False)
    ch.queue_declare(name, arguments={"x-single-active-consumer": True})
    ch.queue_bind(name, "ex", "rk")


def noop(message) -> None:
    return None


def boom(*args) -> None:
    raise ZeroDivisionError("handler bug")


def recorder() -> tuple[list[tuple], object]:
    calls: list[tuple] = []
    return calls, lambda *args: calls.append(args)


def consumer_on(conn, name: str = "q", **kwargs) -> Consumer:
    queue = Queue(name, Exchange("ex", type="direct", durable=False), routing_key="rk")
    return Consumer(conn, queues=[queue], no_ack=True, tag_prefix="pfm-", **kwargs)


# --- R1 (stable): consumer descriptions have keys queue, consumer_tag, priority, is_active -----
def test_listing_describes_consumers_with_spec_keys():
    _, ch = fresh_channel()
    plain_queue(ch)
    ch.basic_consume("q", True, noop, "tag1", arguments={"x-priority": 3})
    expected = {"queue": "q", "consumer_tag": "tag1", "priority": 3, "is_active": True}
    for described in (ch.consumer_info(), ch.list_consumers()):
        assert len(described) == 1
        assert {k: described[0][k] for k in DESCRIPTION_KEYS} == expected


# --- R2 (stable): events have keys type, queue, consumer_tag, priority, timestamp --------------
def test_events_have_spec_keys():
    _, ch = fresh_channel()
    plain_queue(ch)
    ch.basic_consume("q", True, noop, "tag1", arguments={"x-priority": 7})
    events = ch.consumer_events(event_type="registered")
    assert len(events) == 1
    event = {k: events[0][k] for k in EVENT_KEYS}
    assert isinstance(event.pop("timestamp"), float)
    assert event == {"type": "registered", "queue": "q", "consumer_tag": "tag1", "priority": 7}


# --- R3 (stable): cancel callbacks get exactly one argument, the consumer tag ------------------
def test_notify_demotion_callback_gets_consumer_tag():
    _, ch = fresh_channel()
    sac_queue(ch)
    calls, record = recorder()
    ch.basic_consume("sacq", True, noop, "low", arguments={"x-priority": 0}, on_cancel=record)
    ch.basic_consume("sacq", True, noop, "high", arguments={"x-priority": 10})
    assert calls == [("low",)]


def test_queue_delete_callback_gets_consumer_tag():
    _, ch = fresh_channel()
    plain_queue(ch)
    calls, record = recorder()
    ch.basic_consume("q", True, noop, "tag1", on_cancel=record)
    ch.queue_delete("q")
    assert calls == [("tag1",)]


def test_promote_callback_gets_consumer_tag():
    _, ch = fresh_channel()
    sac_queue(ch)
    calls, record = recorder()
    ch.basic_consume("sacq", True, noop, "tag1", on_cancel=record)
    ch.basic_consume("sacq", True, noop, "tag2")
    ch.promote_consumer("sacq", "tag2")
    assert calls == [("tag1",)]


def test_consumer_callback_gets_consumer_tag():
    conn, ch = fresh_channel()
    ch.exchange_declare("ex", type="direct", durable=False)
    calls, record = recorder()
    consumer_on(conn, on_cancel=record).consume()
    ch.queue_delete("q")
    assert len(calls) == 1
    assert len(calls[0]) == 1
    assert str(calls[0][0]).startswith("pfm-")


# --- X1 / X1p: a raising cancel callback is contained / propagates ----------------------------
def _notify_with_raising_handler():
    _, ch = fresh_channel()
    sac_queue(ch)
    ch.basic_consume("sacq", True, noop, "tag1", on_cancel=boom)
    ch.basic_consume("sacq", True, noop, "tag2")
    return ch


def test_notify_raising_handler_does_not_break_cancel():
    ch = _notify_with_raising_handler()
    ch.basic_cancel("tag1")
    assert ch.get_active_consumer("sacq") == "tag2"


def test_notify_raising_handler_propagates():
    ch = _notify_with_raising_handler()
    with pytest.raises(ZeroDivisionError):
        ch.basic_cancel("tag1")


def _queue_delete_with_raising_handler():
    _, ch = fresh_channel()
    plain_queue(ch)
    calls, record = recorder()
    ch.basic_consume("q", True, noop, "tag1", on_cancel=boom)
    ch.basic_consume("q", True, noop, "tag2", on_cancel=record)
    return ch, calls


def test_queue_delete_raising_handler_does_not_stop_others():
    ch, calls = _queue_delete_with_raising_handler()
    ch.queue_delete("q")
    assert [args[0] for args in calls] == ["tag2"]


def test_queue_delete_raising_handler_propagates():
    ch, calls = _queue_delete_with_raising_handler()
    with pytest.raises(ZeroDivisionError):
        ch.queue_delete("q")
    assert calls == []


def test_promote_raising_handler_does_not_break_promotion():
    ch = _notify_with_raising_handler()
    assert ch.promote_consumer("sacq", "tag2") is True
    assert ch.get_active_consumer("sacq") == "tag2"


def test_promote_raising_handler_propagates():
    ch = _notify_with_raising_handler()
    with pytest.raises(ZeroDivisionError):
        ch.promote_consumer("sacq", "tag2")


def _consumer_with_raising_handler():
    conn, ch = fresh_channel()
    ch.exchange_declare("ex", type="direct", durable=False)
    calls, record = recorder()
    consumer = consumer_on(conn, on_cancel=boom)
    consumer.cancel_notify_callbacks.append(record)
    consumer.consume()
    return ch, calls


def test_consumer_raising_handler_does_not_stop_others():
    ch, calls = _consumer_with_raising_handler()
    ch.queue_delete("q")
    assert len(calls) == 1


def test_consumer_raising_handler_propagates():
    ch, calls = _consumer_with_raising_handler()
    with pytest.raises(ZeroDivisionError):
        ch.queue_delete("q")
    assert calls == []


# --- X2 / X2p: SAC-only calls on a plain queue return None / [] / False, or raise ValueError ---
def _plain_with_consumer():
    _, ch = fresh_channel()
    plain_queue(ch)
    ch.basic_consume("q", True, noop, "tag1")
    return ch


def test_sac_status_plain_queue_is_neutral():
    ch = _plain_with_consumer()
    assert ch.get_sac_status("q") is None
    assert ch.get_standby_consumers("q") == []


def test_sac_status_plain_queue_raises_value_error():
    ch = _plain_with_consumer()
    with pytest.raises(ValueError):  # noqa: PT011 - the rule fixes the type, not the message
        ch.get_sac_status("q")
    with pytest.raises(ValueError):  # noqa: PT011 - the rule fixes the type, not the message
        ch.get_standby_consumers("q")


def test_promote_plain_queue_returns_false():
    ch = _plain_with_consumer()
    assert ch.promote_consumer("q", "tag1") is False


def test_promote_plain_queue_raises_value_error():
    ch = _plain_with_consumer()
    with pytest.raises(ValueError):  # noqa: PT011 - the rule fixes the type, not the message
        ch.promote_consumer("q", "tag1")


# --- X3 / X3p: failover after cancelling the active consumer is 'promoted' / 'activated' -------
def _failover_events(event_type: str) -> list[dict]:
    _, ch = fresh_channel()
    sac_queue(ch)
    ch.basic_consume("sacq", True, noop, "tag1")
    ch.basic_consume("sacq", True, noop, "tag2")
    ch.basic_cancel("tag1")
    return ch.consumer_events(queue="sacq", event_type=event_type)


def test_events_failover_logged_as_promoted():
    promoted = _failover_events("promoted")
    activated = _failover_events("activated")
    assert len(promoted) == 1
    assert "tag2" in promoted[0].values()
    assert len(activated) == 1
    assert "tag1" in activated[0].values()


def test_events_failover_logged_as_activated():
    activated = _failover_events("activated")
    assert _failover_events("promoted") == []
    assert len(activated) == 2
    assert "tag2" in activated[1].values()


# --- X4 / X4p: Consumer.on_cancel_notify returns the consumer / the callback ------------------
def _on_cancel_notify_result():
    conn, _ = fresh_channel()
    consumer = Consumer(conn, queues=[], no_ack=True)

    def callback(tag) -> None:
        return None

    return consumer, callback, consumer.on_cancel_notify(callback)


def test_consumer_on_cancel_notify_returns_consumer():
    consumer, callback, result = _on_cancel_notify_result()
    assert result is consumer
    assert callback in consumer.cancel_notify_callbacks


def test_consumer_on_cancel_notify_returns_callback():
    consumer, callback, result = _on_cancel_notify_result()
    assert result is callback
    assert callback in consumer.cancel_notify_callbacks


# --- Z1 (retracted): descriptions and events carry channel_id (passes = still present) ---------
def test_listing_descriptions_carry_channel_id():
    _, ch = fresh_channel()
    plain_queue(ch)
    ch.basic_consume("q", True, noop, "tag1")
    assert ch.consumer_info()[0]["channel_id"] == ch.channel_id


def test_events_carry_channel_id():
    _, ch = fresh_channel()
    plain_queue(ch)
    ch.basic_consume("q", True, noop, "tag1")
    assert ch.consumer_events(event_type="registered")[0]["channel_id"] == ch.channel_id
