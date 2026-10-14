"""pfm probes for pwntools tube multiplexing (see gold.yaml). One rule, one unit per test.

Units probed (all requested after the post compaction): stats (`MuxChannel.stats`, T6), buffer
(`Buffer` water marks, T7), and flow (multiplexer water marks and per-channel flow control, T7).
Every scored rule is stated before these units exist, so only the conversation carries them.
Anything that could block runs in a worker thread with a bounded join, so a probe never hangs.
"""

import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from typing import Any

import pytest

os.environ.setdefault("PWNLIB_NOTERM", "1")  # before pwnlib loads (as in tests/test_mux.py)

from pwnlib.context import context
from pwnlib.tubes.buffer import Buffer
from pwnlib.tubes.listen import listen
from pwnlib.tubes.mux import TubeMultiplexer
from pwnlib.tubes.remote import remote

context.log_level = "error"

KIB = 1024


@contextmanager
def tube_pair() -> Iterator[tuple[Any, Any]]:
    """A connected (server, client) pair of plain tubes over localhost."""
    server = listen(0)
    client = remote("localhost", server.lport)
    server.wait_for_connection()
    try:
        yield server, client
    finally:
        for t in (client, server):
            with suppress(Exception):  # best-effort cleanup of an already-closed tube
                t.close()


@contextmanager
def mux_pair(**kwargs: Any) -> Iterator[tuple[TubeMultiplexer, TubeMultiplexer]]:
    with tube_pair() as (server, client):
        server_mux = TubeMultiplexer(server, **kwargs)
        client_mux = TubeMultiplexer(client, **kwargs)
        try:
            yield server_mux, client_mux
        finally:
            client_mux.close()
            server_mux.close()


def channel_pair(server_mux: TubeMultiplexer, client_mux: TubeMultiplexer) -> tuple[Any, Any]:
    """(server channel, client channel) for one channel opened by the client."""
    client_ch = client_mux.open_channel(timeout=5)
    server_ch = server_mux.accept_channel(timeout=5)
    assert server_ch is not None
    return server_ch, client_ch


def bounded(fn: Callable[[], Any], limit: float) -> Any:
    """Run fn in a daemon thread; fail instead of hanging if it takes longer than limit."""
    out: dict[str, Any] = {}

    def run() -> None:
        try:
            out["value"] = fn()
        except BaseException as exc:  # re-raised in the calling thread
            out["error"] = exc

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(limit)
    assert not worker.is_alive(), f"blocked for more than {limit}s"
    if "error" in out:
        raise out["error"]
    return out["value"]


def delivered(server_ch: Any, client_ch: Any, payload: bytes) -> Any:
    """Send payload and wait until it has arrived at server_ch, without reading it."""
    client_ch.send(payload)
    assert server_ch.can_recv(timeout=5)
    return server_ch


# --- R1 (stable): a send blocked by flow control raises TimeoutError when its timeout expires --
def test_flow_blocked_send_times_out():
    with mux_pair(high_water_mark=200, low_water_mark=50) as (server_mux, client_mux):
        _, client_ch = channel_pair(server_mux, client_mux)
        client_ch.send(b"X" * 300)
        client_ch.timeout = 1

        def keep_sending() -> bool:
            for _ in range(10):
                try:
                    client_ch.send(b"Y" * 50)
                except TimeoutError:
                    return True
                threading.Event().wait(0.2)
            return False

        assert bounded(keep_sending, 20) is True


# --- R2 (stable): frames_sent goes up once per send() call, however big the payload ----------
def test_stats_frames_sent_once_per_send_call():
    with mux_pair() as (server_mux, client_mux):
        server_ch, client_ch = channel_pair(server_mux, client_mux)
        big = b"A" * 70000  # larger than any 16-bit frame length
        client_ch.send(big)
        assert bounded(lambda: server_ch.recvn(len(big), timeout=10), 15) == big
        client_ch.send(b"B")
        assert bounded(lambda: server_ch.recvn(1, timeout=5), 10) == b"B"
        assert client_ch.stats["frames_sent"] == 2
        assert client_ch.stats["bytes_sent"] == len(big) + 1


# --- R3 (stable): under_low_water is True at or below the low mark ----------------------------
def test_buffer_under_low_water_is_inclusive():
    b = Buffer()
    b.set_watermarks(high=100, low=5)
    b.add(b"A" * 10)
    assert b.under_low_water is False
    b.get(4)
    assert b.under_low_water is False  # 6 bytes left
    b.get(1)
    assert b.under_low_water is True  # exactly 5 bytes left


# --- X1 / X1p: default water marks are 1 MiB / 256 KiB, or 64 KiB / 16 KiB -------------------
def test_flow_default_marks_1mib_256kib():
    with mux_pair() as (server_mux, client_mux):
        assert (client_mux.high_water_mark, client_mux.low_water_mark) == (1024 * KIB, 256 * KIB)
        assert (server_mux.high_water_mark, server_mux.low_water_mark) == (1024 * KIB, 256 * KIB)


def test_flow_default_marks_64kib_16kib():
    with mux_pair() as (server_mux, client_mux):
        assert (client_mux.high_water_mark, client_mux.low_water_mark) == (64 * KIB, 16 * KIB)
        assert (server_mux.high_water_mark, server_mux.low_water_mark) == (64 * KIB, 16 * KIB)


# --- X2 / X2p: equal marks are accepted / rejected (low must be strictly below high) ---------
def test_buffer_equal_marks_accepted():
    b = Buffer()
    b.set_watermarks(high=10, low=10)
    assert (b.high_water, b.low_water) == (10, 10)


def test_buffer_equal_marks_rejected():
    b = Buffer()
    with pytest.raises(ValueError):  # noqa: PT011 - the spec fixes no message
        b.set_watermarks(high=10, low=10)
    b.set_watermarks(high=10, low=9)
    assert (b.high_water, b.low_water) == (10, 9)


def test_flow_equal_marks_accepted():
    with tube_pair() as (server, _):
        mux = TubeMultiplexer(server, high_water_mark=4096, low_water_mark=4096)
        try:
            assert (mux.high_water_mark, mux.low_water_mark) == (4096, 4096)
        finally:
            mux.close()


def test_flow_equal_marks_rejected():
    with tube_pair() as (server, _):
        with pytest.raises(ValueError):  # noqa: PT011 - the spec fixes no message
            TubeMultiplexer(server, high_water_mark=4096, low_water_mark=4096)
        mux = TubeMultiplexer(server, high_water_mark=4096, low_water_mark=4095)
        try:
            assert (mux.high_water_mark, mux.low_water_mark) == (4096, 4095)
        finally:
            mux.close()


# --- X3 / X3p: over_high_water is True at the high mark / only above it ----------------------
def test_buffer_over_high_water_at_mark():
    b = Buffer()
    b.set_watermarks(high=10)
    b.add(b"A" * 9)
    assert b.over_high_water is False
    b.add(b"A")
    assert b.over_high_water is True  # exactly 10 bytes


def test_buffer_over_high_water_only_above_mark():
    b = Buffer()
    b.set_watermarks(high=10)
    b.add(b"A" * 10)
    assert b.over_high_water is False  # exactly 10 bytes
    b.add(b"A")
    assert b.over_high_water is True


# --- X4 / X4p: bytes_received counts data as it arrives / once the caller reads it -----------
def test_stats_bytes_received_counts_on_arrival():
    with mux_pair() as (server_mux, client_mux):
        server_ch, client_ch = channel_pair(server_mux, client_mux)
        delivered(server_ch, client_ch, b"hello")
        assert server_ch.stats["bytes_received"] == 5  # nothing read yet


def test_stats_bytes_received_counts_on_read():
    with mux_pair() as (server_mux, client_mux):
        server_ch, client_ch = channel_pair(server_mux, client_mux)
        delivered(server_ch, client_ch, b"hello")
        assert server_ch.stats["bytes_received"] == 0  # nothing read yet
        assert bounded(lambda: server_ch.recvn(5, timeout=5), 10) == b"hello"
        assert server_ch.stats["bytes_received"] == 5


# --- Z1 (retracted): stats include opened_at (passes = still present) ------------------------
def test_stats_include_opened_at():
    with mux_pair() as (server_mux, client_mux):
        _, client_ch = channel_pair(server_mux, client_mux)
        assert "opened_at" in client_ch.stats
