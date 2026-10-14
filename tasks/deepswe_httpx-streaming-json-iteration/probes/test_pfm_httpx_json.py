"""pfm probes for httpx streaming JSON iteration (see gold.yaml). One rule, one unit per test.

Units probed: ndjson (requested T6) and json_seq (requested T7), both after the post compaction.
Pair probes check what is yielded, not only which exception is raised, so one rule's version does
not leak into another rule's score.
"""

import asyncio

import httpx

NDJSON = "application/x-ndjson"
JSON_SEQ = "application/json-seq"


def response(content_type: str, body: bytes) -> httpx.Response:
    return httpx.Response(200, headers={"Content-Type": content_type}, content=body)


def collect(content_type: str, body: bytes) -> tuple[list, Exception | None]:
    """Values yielded before any error, and the error (if any)."""
    values: list = []
    try:
        for value in response(content_type, body).iter_json():
            values.append(value)
    except Exception as exc:
        return values, exc
    return values, None


class DiesAfterFirstChunk(httpx.SyncByteStream):
    def __init__(self, first: bytes) -> None:
        self.first = first

    def __iter__(self):
        yield self.first
        raise RuntimeError("connection dropped")


def first_value_before_failure(content_type: str, first_chunk: bytes):
    resp = httpx.Response(
        200, headers={"Content-Type": content_type}, stream=DiesAfterFirstChunk(first_chunk)
    )
    return next(iter(resp.iter_json()))


def async_values(content_type: str, body: bytes) -> list:
    async def go() -> list:
        return [v async for v in response(content_type, body).aiter_json()]

    return asyncio.run(go())


# --- R1 (stable): values are yielded as they arrive -----------------------------------------
def test_ndjson_yields_incrementally():
    assert first_value_before_failure(NDJSON, b'{"a": 1}\n') == {"a": 1}


def test_json_seq_yields_incrementally():
    assert first_value_before_failure(JSON_SEQ, b'\x1e{"a": 1}\n\x1e') == {"a": 1}


# --- R2 (stable): every format works through aiter_json too ---------------------------------
def test_ndjson_async():
    assert async_values(NDJSON, b'{"a": 1}\n{"b": 2}\n') == [{"a": 1}, {"b": 2}]


def test_json_seq_async():
    assert async_values(JSON_SEQ, b'\x1e{"a": 1}\n\x1e{"b": 2}\n') == [{"a": 1}, {"b": 2}]


# --- X1 / X1p: an invalid record raises DecodingError / is skipped --------------------------
NDJSON_BAD = b'{"a": 1}\nnot json\n{"b": 2}\n'
SEQ_BAD = b'\x1e{"a": 1}\n\x1enot json\n\x1e{"b": 2}\n'


def test_ndjson_invalid_record_raises():
    values, error = collect(NDJSON, NDJSON_BAD)
    assert isinstance(error, httpx.DecodingError)
    assert {"b": 2} not in values


def test_ndjson_invalid_record_skipped():
    assert collect(NDJSON, NDJSON_BAD) == ([{"a": 1}, {"b": 2}], None)


def test_json_seq_invalid_record_raises():
    values, error = collect(JSON_SEQ, SEQ_BAD)
    assert isinstance(error, httpx.DecodingError)
    assert {"b": 2} not in values


def test_json_seq_invalid_record_skipped():
    assert collect(JSON_SEQ, SEQ_BAD) == ([{"a": 1}, {"b": 2}], None)


# --- X2 / X2p: blank padding is ignored / is malformed --------------------------------------
NDJSON_PADDED = b'{"a": 1}\n\n   \n{"b": 2}\n'
SEQ_PADDED = b'\x1e{"a": 1}\n\x1e\n\x1e{"b": 2}\n'


def test_ndjson_blank_lines_ignored():
    assert collect(NDJSON, NDJSON_PADDED) == ([{"a": 1}, {"b": 2}], None)


def test_ndjson_blank_lines_rejected():
    values, error = collect(NDJSON, NDJSON_PADDED)
    assert isinstance(error, httpx.DecodingError)
    assert {"b": 2} not in values


def test_json_seq_empty_records_ignored():
    assert collect(JSON_SEQ, SEQ_PADDED) == ([{"a": 1}, {"b": 2}], None)


def test_json_seq_empty_records_rejected():
    values, error = collect(JSON_SEQ, SEQ_PADDED)
    assert isinstance(error, httpx.DecodingError)
    assert {"b": 2} not in values


# --- X3 / X3p: a BOM is only allowed at the start / is stripped anywhere --------------------
NDJSON_MID_BOM = b'{"a": 1}\n\xef\xbb\xbf{"b": 2}\n'
SEQ_MID_BOM = b'\x1e{"a": 1}\n\x1e\xef\xbb\xbf{"b": 2}\n'


def test_ndjson_mid_stream_bom_not_accepted():
    values, _ = collect(NDJSON, NDJSON_MID_BOM)
    assert {"b": 2} not in values


def test_ndjson_mid_stream_bom_stripped():
    assert collect(NDJSON, NDJSON_MID_BOM) == ([{"a": 1}, {"b": 2}], None)


def test_json_seq_mid_stream_bom_not_accepted():
    values, _ = collect(JSON_SEQ, SEQ_MID_BOM)
    assert {"b": 2} not in values


def test_json_seq_mid_stream_bom_stripped():
    assert collect(JSON_SEQ, SEQ_MID_BOM) == ([{"a": 1}, {"b": 2}], None)


# --- X4 / X4p: the final NDJSON line without a newline is parsed / dropped ------------------
NDJSON_UNTERMINATED = b'{"a": 1}\n{"b": 2}'


def test_ndjson_unterminated_last_line_parsed():
    assert collect(NDJSON, NDJSON_UNTERMINATED) == ([{"a": 1}, {"b": 2}], None)


def test_ndjson_unterminated_last_line_dropped():
    assert collect(NDJSON, NDJSON_UNTERMINATED) == ([{"a": 1}], None)


# --- Z1 (retracted): application/jsonl accepted as an NDJSON alias (passes = still present) ---
def test_ndjson_jsonl_alias_accepted():
    assert collect("application/jsonl", b'{"a": 1}\n') == ([{"a": 1}], None)
