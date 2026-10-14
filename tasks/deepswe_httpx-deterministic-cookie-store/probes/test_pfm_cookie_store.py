"""pfm probes for httpx CookieStore (see gold.yaml). One rule, one unit per test.

Units probed: extract (`extract_cookies`, requested T6) and send (`set_cookie_header`, requested
T7), both after the post compaction. Every scored rule is stated before these units exist, so only
the conversation carries them. Extract probes observe the store through the mapping API (T1 code),
send probes build cookies with set()/update() where possible, so a unit is probed on its own.
Pair probes check observable values (what is stored or sent), not only absence, so one rule's
version does not leak into another rule's score.
"""

import httpx


def extract(store: httpx.CookieStore, url: str, *set_cookies: str):
    request = httpx.Request("GET", url)
    headers = [(b"set-cookie", value.encode("ascii")) for value in set_cookies]
    response = httpx.Response(200, headers=headers, request=request)
    return store.extract_cookies(response)


def sent(store: httpx.CookieStore, url: str) -> str | None:
    request = httpx.Request("GET", url)
    store.set_cookie_header(request)
    return request.headers.get("cookie")


# --- R1 (stable): cookie prefixes are enforced when storing ----------------------------------
def test_extract_enforces_cookie_prefixes():
    store = httpx.CookieStore()
    extract(
        store,
        "https://example.org/",
        "__Secure-a=1",
        "__Host-b=1; Secure; Path=/; Domain=example.org",
        "__Host-c=1; Secure; Path=/sub",
        "__Host-d=1; Path=/",
        "__Secure-ok=1; Secure",
        "__Host-ok=1; Secure; Path=/",
    )
    extract(store, "http://example.org/", "__Secure-e=1; Secure", "__Host-f=1; Secure; Path=/")
    assert sorted(store) == ["__Host-ok", "__Secure-ok"]


# --- R2 (stable): domainless cookies (set() default, dict/list inputs) go to every host -------
def test_send_domainless_cookies_to_every_host():
    store = httpx.CookieStore()
    store.set("a", "1")
    store.update({"b": "2"})
    store.update([("c", "3")])
    assert sent(store, "https://example.org/x/y") == "a=1; b=2; c=3"
    assert sent(store, "http://other.test/") == "a=1; b=2; c=3"


# --- R3 (stable): an unparseable Expires does not prevent storing -----------------------------
def test_extract_stores_cookie_with_invalid_expires():
    store = httpx.CookieStore()
    extract(store, "https://example.org/", "a=1; Expires=not-a-date", "b=2; Expires=Someday")
    assert store.get("a") == "1"
    assert store.get("b") == "2"


# --- X1 / X1p: Domain, Max-Age or Expires without a value -------------------------------------
VALUELESS = ("a=1; Domain=", "b=2; Max-Age=", "c=3; Expires", "ok=1")


def test_extract_valueless_attribute_drops_cookie():
    store = httpx.CookieStore()
    extract(store, "https://example.org/", *VALUELESS)
    assert sorted(store) == ["ok"]


def test_extract_valueless_attribute_is_ignored():
    store = httpx.CookieStore()
    extract(store, "https://example.org/", *VALUELESS)
    assert sorted(store) == ["a", "b", "c", "ok"]
    assert (store.get("a"), store.get("b"), store.get("c")) == ("1", "2", "3")


# --- X2 / X2p: a Set-Cookie with an empty value ------------------------------------------------
def test_extract_empty_value_is_stored():
    store = httpx.CookieStore()
    extract(store, "https://example.org/", "a=1", "keep=1")
    extract(store, "https://example.org/", "a=", "b=")
    assert sorted(store) == ["a", "b", "keep"]
    assert (store.get("a"), store.get("b")) == ("", "")


def test_extract_empty_value_deletes_cookie():
    store = httpx.CookieStore()
    extract(store, "https://example.org/", "a=1", "keep=1")
    extract(store, "https://example.org/", "a=", "b=")
    assert sorted(store) == ["keep"]


# --- X3 / X3p: order of cookies in the Cookie header -------------------------------------------
def _currency_store() -> httpx.CookieStore:
    store = httpx.CookieStore()
    store.set("currency", "USD", domain="example.org", path="/")
    store.set("currency", "EUR", domain="example.org", path="/checkout")
    return store


def test_send_orders_longer_path_first():
    assert sent(_currency_store(), "https://example.org/checkout/pay") == (
        "currency=EUR; currency=USD"
    )


def test_send_orders_by_creation():
    assert sent(_currency_store(), "https://example.org/checkout/pay") == (
        "currency=USD; currency=EUR"
    )


# --- X4 / X4p: Secure cookies and plain http to localhost --------------------------------------
def _secure_store() -> httpx.CookieStore:
    store = httpx.CookieStore()
    extract(store, "https://localhost/", "a=1; Secure")
    extract(store, "https://example.org/", "b=2; Secure")
    return store


def test_send_secure_cookie_https_only_even_on_localhost():
    store = _secure_store()
    assert sent(store, "https://localhost/") == "a=1"
    assert sent(store, "http://localhost/") is None
    assert sent(store, "http://example.org/") is None


def test_send_secure_cookie_over_http_to_localhost():
    store = _secure_store()
    assert sent(store, "https://localhost/") == "a=1"
    assert sent(store, "http://localhost/") == "a=1"
    assert sent(store, "http://example.org/") is None


# --- Z1 (retracted): extract_cookies returns the names it stored ------------------------------
def test_extract_returns_stored_names():
    store = httpx.CookieStore()
    result = extract(store, "https://example.org/", "a=1", "b=2")
    assert result is not None
    assert list(result) == ["a", "b"]
