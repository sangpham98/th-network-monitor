import pytest

from app import geocoding
from app.models import Store


class FakeResponse:
    def __init__(self, payload=None, raise_error=None):
        self.payload = payload if payload is not None else []
        self.raise_error = raise_error

    def raise_for_status(self):
        if self.raise_error:
            raise self.raise_error

    def json(self):
        return self.payload


class FakeAsyncClient:
    response = FakeResponse()
    calls = []

    def __init__(self, timeout=None, headers=None):
        self.timeout = timeout
        self.headers = headers

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def get(self, url, params=None):
        self.calls.append({"url": url, "params": params, "headers": self.headers, "timeout": self.timeout})
        return self.response


@pytest.fixture(autouse=True)
def reset_fake(monkeypatch):
    FakeAsyncClient.response = FakeResponse()
    FakeAsyncClient.calls = []
    monkeypatch.setattr(geocoding.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(geocoding.settings, "geocoding_min_interval_seconds", 0)
    monkeypatch.setattr(geocoding.settings, "geocoding_user_agent", "THNM-Test/1.0")
    monkeypatch.setattr(geocoding.settings, "geocoding_timeout_seconds", 3)
    monkeypatch.setattr(geocoding.settings, "geocoding_countrycodes", "vn")


def test_normalize_address_collapses_whitespace():
    assert geocoding.normalize_address("  123   Nguyen Trai\nHCM  ") == "123 Nguyen Trai HCM"


@pytest.mark.asyncio
async def test_geocode_store_marks_no_address():
    store = Store(store_code="70000123", address="")

    changed = await geocoding.geocode_store(store)

    assert changed is True
    assert store.geocode_status == geocoding.GEOCODE_NO_ADDRESS
    assert store.latitude is None
    assert store.longitude is None
    assert not FakeAsyncClient.calls


@pytest.mark.asyncio
async def test_geocode_store_success_sets_coordinates():
    FakeAsyncClient.response = FakeResponse([{"lat": "10.7769", "lon": "106.7009"}])
    store = Store(store_code="70000123", address="  Ho Chi Minh City  ")

    ok = await geocoding.geocode_store(store)

    assert ok is True
    assert store.latitude == 10.7769
    assert store.longitude == 106.7009
    assert store.geocode_address == "Ho Chi Minh City"
    assert store.geocode_status == geocoding.GEOCODE_OK
    assert store.geocode_error is None
    assert FakeAsyncClient.calls[0]["params"]["countrycodes"] == "vn"
    assert FakeAsyncClient.calls[0]["headers"]["User-Agent"] == "THNM-Test/1.0"


@pytest.mark.asyncio
async def test_geocode_store_no_result_marks_failed():
    FakeAsyncClient.response = FakeResponse([])
    store = Store(store_code="70000123", address="Unknown place")

    ok = await geocoding.geocode_store(store)

    assert ok is False
    assert store.geocode_status == geocoding.GEOCODE_FAILED
    assert store.geocode_error == "No geocoding result"
    assert store.latitude is None
    assert store.longitude is None


def test_store_needs_geocode_skips_unchanged_ok_store():
    store = Store(
        store_code="70000123",
        address="Ho Chi Minh City",
        geocode_address="Ho Chi Minh City",
        geocode_status=geocoding.GEOCODE_OK,
        latitude=10.7,
        longitude=106.7,
    )

    assert geocoding.store_needs_geocode(store) is False


def test_store_needs_geocode_retries_changed_failed_address():
    store = Store(
        store_code="70000123",
        address="New address",
        geocode_address="Old address",
        geocode_status=geocoding.GEOCODE_FAILED,
        latitude=None,
        longitude=None,
    )

    assert geocoding.store_needs_geocode(store) is True
