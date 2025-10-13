from unittest.mock import MagicMock

import pytest
import requests

from application import worker


_DEF_USERNAME = "admin"
_DEF_PASSWORD = "admin"


def setup_function():
    worker._INTERNAL_TOKEN_CACHE["token"] = None
    worker._INTERNAL_TOKEN_CACHE["expires_at"] = None
    worker.settings.INTERNAL_SERVICE_USERNAME = _DEF_USERNAME
    worker.settings.INTERNAL_SERVICE_PASSWORD = _DEF_PASSWORD


def teardown_function():
    worker._INTERNAL_TOKEN_CACHE["token"] = None
    worker._INTERNAL_TOKEN_CACHE["expires_at"] = None
    worker.settings.INTERNAL_SERVICE_USERNAME = _DEF_USERNAME
    worker.settings.INTERNAL_SERVICE_PASSWORD = _DEF_PASSWORD


def test_get_internal_service_token_fetches_and_caches(monkeypatch):
    class DummyResponse:
        content = b'{"token": "cached-token", "expires_at": "2099-01-01T00:00:00+00:00"}'

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "token": "cached-token",
                "expires_at": "2099-01-01T00:00:00+00:00",
            }

    post_mock = MagicMock(return_value=DummyResponse())

    monkeypatch.setattr(worker.requests, "post", post_mock)

    token = worker._get_internal_service_token()
    assert token == "cached-token"
    assert post_mock.call_count == 1

    token_again = worker._get_internal_service_token()
    assert token_again == "cached-token"
    assert post_mock.call_count == 1


def test_get_internal_service_token_handles_missing_credentials(monkeypatch):
    monkeypatch.setattr(worker.settings, "INTERNAL_SERVICE_USERNAME", None)
    monkeypatch.setattr(worker.settings, "INTERNAL_SERVICE_PASSWORD", None)

    token = worker._get_internal_service_token()
    assert token is None


def test_upload_index_retries_on_unauthorized(monkeypatch, tmp_path):
    # Prepare fake index files
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    faiss_file = index_dir / "index.faiss"
    pkl_file = index_dir / "index.pkl"
    faiss_file.write_bytes(b"faiss")
    pkl_file.write_bytes(b"pkl")

    # Ensure settings point to FAISS to exercise file logic
    monkeypatch.setattr(worker.settings, "VECTOR_STORE", "faiss")

    # Simulate token refresh behaviour
    worker._INTERNAL_TOKEN_CACHE["token"] = "stale-token"
    worker._INTERNAL_TOKEN_CACHE["expires_at"] = None

    def fake_get_token():
        fake_get_token.calls += 1
        if fake_get_token.calls == 1:
            return "stale-token"
        return "fresh-token"

    fake_get_token.calls = 0

    class DummyResponse:
        def __init__(self, status_code):
            self.status_code = status_code

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(f"status {self.status_code}")

    responses = [DummyResponse(401), DummyResponse(200)]

    captured_headers = []

    def post_mock(url, files=None, data=None, headers=None):
        idx = post_mock.call_count
        post_mock.call_count += 1
        captured_headers.append(headers or {})
        return responses[idx]

    post_mock.call_count = 0

    monkeypatch.setattr(worker, "_get_internal_service_token", fake_get_token)
    monkeypatch.setattr(worker.requests, "post", post_mock)

    file_data = {
        "name": "job",
        "file": "file",
        "user": "u",
        "tokens": 1,
        "retriever": "classic",
        "id": "1",
        "type": "local",
        "file_path": str(index_dir),
        "directory_structure": "{}",
    }

    worker.upload_index(str(index_dir), file_data)

    assert post_mock.call_count == 2
    assert fake_get_token.calls == 2
    assert captured_headers[0].get("Authorization") == "Bearer stale-token"
    assert captured_headers[1].get("Authorization") == "Bearer fresh-token"


def test_upload_index_includes_authorization_when_available(monkeypatch, tmp_path):
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    (index_dir / "index.faiss").write_bytes(b"faiss")
    (index_dir / "index.pkl").write_bytes(b"pkl")

    monkeypatch.setattr(worker.settings, "VECTOR_STORE", "faiss")

    headers_seen = []

    class DummyResponse:
        status_code = 200

        def raise_for_status(self):
            return None

    def fake_post(url, files=None, data=None, headers=None):
        headers_seen.append(headers or {})
        return DummyResponse()

    monkeypatch.setattr(worker.requests, "post", fake_post)
    monkeypatch.setattr(worker, "_get_internal_service_token", lambda: "token-123")

    file_data = {
        "name": "job",
        "file": "file",
        "user": "u",
        "tokens": 1,
        "retriever": "classic",
        "id": "1",
        "type": "local",
        "file_path": str(index_dir),
        "directory_structure": "{}",
    }

    worker.upload_index(str(index_dir), file_data)

    assert headers_seen
    assert headers_seen[0].get("Authorization") == "Bearer token-123"
