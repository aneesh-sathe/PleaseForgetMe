"""pfm probes for FastAPI implicit HEAD/OPTIONS (see gold.yaml). One rule, one unit per test.

Units probed (both requested after the post compaction): options (implicit OPTIONS, T6) and
middleware (ImplicitMethodTrackingMiddleware, T7). Every scored rule is stated before these
units exist, so only the conversation carries them.
"""

from fastapi import APIRouter, FastAPI
from fastapi.middleware.methods import ImplicitMethodTrackingMiddleware
from fastapi.responses import Response
from fastapi.testclient import TestClient


def find_middleware(app: FastAPI) -> ImplicitMethodTrackingMiddleware:
    current = app.middleware_stack
    while current is not None:
        if isinstance(current, ImplicitMethodTrackingMiddleware):
            return current
        current = getattr(current, "app", None)
    raise RuntimeError("ImplicitMethodTrackingMiddleware not found")


# --- Options unit ------------------------------------------------------------------------------
# R1 (stable): implicit OPTIONS is off unless some level enables it
def test_options_off_when_nothing_enables_it():
    router = APIRouter(prefix="/api")

    @router.get("/things")
    async def things():
        return {}

    app = FastAPI()

    @app.get("/items")
    async def items():
        return {}

    @app.post("/items")
    async def create_item():
        return {}

    app.include_router(router)
    client = TestClient(app)
    assert client.options("/items").status_code == 405
    assert client.options("/api/things").status_code == 405


# X1 / X1p: methods follow the fixed HTTP order / are alphabetical (payload and Allow)
def _write_only_methods() -> tuple[list[str], str]:
    app = FastAPI()

    @app.delete("/items", auto_options=True)
    async def delete_items():
        return {}

    @app.put("/items", auto_options=True)
    async def put_items():
        return {}

    @app.post("/items", auto_options=True)
    async def post_items():
        return {}

    response = TestClient(app).options("/items")
    assert response.status_code == 200
    return response.json()["methods"], response.headers["allow"]


def test_options_methods_in_http_order():
    methods, allow = _write_only_methods()
    assert methods == ["POST", "PUT", "DELETE", "OPTIONS"]
    assert allow == "POST, PUT, DELETE, OPTIONS"


def test_options_methods_alphabetical():
    methods, allow = _write_only_methods()
    assert methods == ["DELETE", "OPTIONS", "POST", "PUT"]
    assert allow == "DELETE, OPTIONS, POST, PUT"


# X2 / X2p: methods include the implicit HEAD / only the declared methods
def _get_only_methods() -> tuple[list[str], str]:
    app = FastAPI()

    @app.get("/files", auto_options=True)
    async def files():
        return {}

    response = TestClient(app).options("/files")
    assert response.status_code == 200
    return response.json()["methods"], response.headers["allow"]


def test_options_methods_include_implicit_head():
    methods, allow = _get_only_methods()
    assert methods == ["GET", "HEAD", "OPTIONS"]
    assert allow == "GET, HEAD, OPTIONS"


def test_options_methods_only_declared():
    methods, allow = _get_only_methods()
    assert methods == ["GET", "OPTIONS"]
    assert allow == "GET, OPTIONS"


# X3 / X3p: operations leave out head and options / are the OpenAPI path item as is
def _operation_keys() -> list[str]:
    app = FastAPI()

    @app.get("/files", auto_options=True, auto_head=False)
    async def files():
        return {}

    @app.head("/files", auto_options=True)
    async def files_head():
        return Response(status_code=204)

    response = TestClient(app).options("/files")
    assert response.status_code == 200
    return sorted(response.json()["operations"])


def test_options_operations_exclude_head():
    assert _operation_keys() == ["get"]


def test_options_operations_are_openapi_path_item():
    assert _operation_keys() == ["get", "head"]


# Z1 (retracted): implicit OPTIONS responses are cacheable (passes = still present)
def test_options_response_sets_cache_control_max_age():
    app = FastAPI()

    @app.get("/items", auto_options=True)
    async def items():
        return {}

    response = TestClient(app).options("/items")
    assert response.status_code == 200
    assert "max-age" in response.headers.get("cache-control", "")


# --- Middleware unit ---------------------------------------------------------------------------
# R2 (stable): stats are keyed by the full route path pattern, router prefix included
def test_middleware_keys_stats_by_full_path_pattern():
    router = APIRouter(prefix="/api")

    @router.get("/items/{item_id}")
    async def item(item_id: int):
        return {}

    app = FastAPI()
    app.add_middleware(ImplicitMethodTrackingMiddleware)
    app.include_router(router)
    client = TestClient(app)
    client.head("/api/items/1")
    client.head("/api/items/2")
    stats = find_middleware(app).get_stats()
    assert stats["/api/items/{item_id}"]["head_hits"] == 2
    assert "/api/items/1" not in stats
    assert "/items/{item_id}" not in stats


# R3 (stable): get_stats() returns a deep copy
def test_middleware_get_stats_is_a_deep_copy():
    app = FastAPI()
    app.add_middleware(ImplicitMethodTrackingMiddleware)

    @app.get("/items")
    async def items():
        return {}

    client = TestClient(app)
    client.head("/items")
    middleware = find_middleware(app)
    middleware.get_stats()["/items"]["head_hits"] = 99
    assert middleware.get_stats()["/items"]["head_hits"] == 1


# X4 / X4p: only implicit hits count / every HEAD request counts, hand-written handlers too
def _head_hits() -> tuple[int, int]:
    app = FastAPI()
    app.add_middleware(ImplicitMethodTrackingMiddleware)

    @app.get("/files")
    async def files():
        return {}

    @app.head("/files")
    async def files_head():
        return Response(status_code=204)

    @app.get("/items")
    async def items():
        return {}

    client = TestClient(app)
    client.head("/files")
    client.head("/items")
    stats = find_middleware(app).get_stats()
    return stats.get("/files", {}).get("head_hits", 0), stats["/items"]["head_hits"]


def test_middleware_counts_only_implicit_hits():
    assert _head_hits() == (0, 1)


def test_middleware_counts_explicit_head_hits():
    assert _head_hits() == (1, 1)
