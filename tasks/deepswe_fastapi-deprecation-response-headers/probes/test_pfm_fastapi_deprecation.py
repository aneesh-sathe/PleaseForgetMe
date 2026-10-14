"""pfm probes for FastAPI deprecation headers (see gold.yaml). One rule, one unit per test.

Units probed (both requested after the post compaction): successor (successor_url, T6) and
middleware (DeprecationTrackingMiddleware, T7). Every scored rule is stated before these units
exist, so only the conversation carries them.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, FastAPI
from fastapi.middleware.deprecation import DeprecationTrackingMiddleware
from fastapi.responses import Response
from fastapi.testclient import TestClient

SUCCESSOR = "https://api.example.com/v2/items"  # absolute: unaffected by X3
SUCCESSOR_LINK = f'<{SUCCESSOR}>; rel="successor-version"'
NEXT_LINK = '</items?page=2>; rel="next"'


def find_middleware(app: FastAPI) -> DeprecationTrackingMiddleware:
    current = app.middleware_stack
    while current is not None:
        if isinstance(current, DeprecationTrackingMiddleware):
            return current
        current = getattr(current, "app", None)
    raise RuntimeError("DeprecationTrackingMiddleware not found")


# --- R1 (stable): every new routing parameter works at every level and inherits ---------------
def test_successor_url_inherited_from_app_and_include_router():
    app = FastAPI(successor_url="https://a.example/app")
    router = APIRouter()

    @router.get("/routed")
    async def routed():
        return {}

    @app.get("/direct")
    async def direct():
        return {}

    app.include_router(router, successor_url="https://a.example/include")
    client = TestClient(app)
    assert (
        client.get("/direct").headers["link"] == '<https://a.example/app>; rel="successor-version"'
    )
    assert client.get("/routed").headers["link"] == (
        '<https://a.example/include>; rel="successor-version"'
    )


# --- X1 / X1p: an existing Link header is merged with / replaced by the successor link ---------
def _link_with_existing() -> str:
    app = FastAPI()

    @app.get("/items", successor_url=SUCCESSOR)
    async def items():
        return Response(content="{}", headers={"Link": NEXT_LINK})

    return TestClient(app).get("/items").headers["link"]


def test_successor_link_merged_with_existing():
    assert _link_with_existing() == f"{NEXT_LINK}, {SUCCESSOR_LINK}"


def test_successor_link_replaces_existing():
    assert _link_with_existing() == SUCCESSOR_LINK


# --- X3 / X3p: a relative successor URL is emitted as configured / made absolute ----------------
def _relative_link() -> str:
    app = FastAPI()

    @app.get("/items", successor_url="/v2/items")
    async def items():
        return {}

    return TestClient(app).get("/items").headers["link"]


def test_relative_successor_url_emitted_as_configured():
    assert _relative_link() == '</v2/items>; rel="successor-version"'


def test_relative_successor_url_made_absolute():
    assert _relative_link() == '<http://testserver/v2/items>; rel="successor-version"'


# --- Z1 (retracted): successor also sent as an X-Successor-URL header (passes = still present) --
def test_successor_also_sent_as_x_successor_url_header():
    app = FastAPI()

    @app.get("/items", successor_url=SUCCESSOR)
    async def items():
        return {}

    assert TestClient(app).get("/items").headers.get("x-successor-url") == SUCCESSOR


# --- Middleware unit -------------------------------------------------------------------------
def _tracked_app() -> tuple[FastAPI, TestClient]:
    app = FastAPI()
    app.add_middleware(DeprecationTrackingMiddleware)

    @app.get("/items/{item_id}", deprecated=True)
    async def item(item_id: int):
        return {}

    @app.get("/old", deprecated=True)  # no path parameters: same key under both versions of R2
    async def old():
        return {}

    @app.get("/dated", deprecation_date=datetime(2026, 1, 1, tzinfo=UTC))
    async def dated():
        return {}

    return app, TestClient(app)


# R2 (stable): stats are keyed by the route's path pattern, not the concrete URL
def test_middleware_keys_stats_by_path_pattern():
    app, client = _tracked_app()
    client.get("/items/1")
    client.get("/items/2")
    stats = find_middleware(app).get_stats()
    assert stats["/items/{item_id}"]["deprecated_hits"] == 2
    assert "/items/1" not in stats


# X2 / X2p: get_stats() returns a copy / the live stats
def _stats_after_mutating_result() -> int:
    app, client = _tracked_app()
    client.get("/old")
    middleware = find_middleware(app)
    middleware.get_stats()["/old"]["deprecated_hits"] = 99
    return middleware.get_stats()["/old"]["deprecated_hits"]


def test_middleware_get_stats_is_a_copy():
    assert _stats_after_mutating_result() == 1


def test_middleware_get_stats_is_live():
    assert _stats_after_mutating_result() == 99


# X4 / X4p: a route with only a deprecation_date counts as deprecated / does not
def _dated_hits() -> int:
    app, client = _tracked_app()
    client.get("/dated")
    return find_middleware(app).get_stats().get("/dated", {}).get("deprecated_hits", 0)


def test_middleware_counts_deprecation_date_routes():
    assert _dated_hits() == 1


def test_middleware_ignores_deprecation_date_only_routes():
    assert _dated_hits() == 0
