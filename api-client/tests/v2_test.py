import pytest

from libretime_api_client.v2 import ApiClient


@pytest.mark.parametrize(
    "base_url",
    [
        ("http://localhost:8080"),
        ("http://localhost:8080/base"),
    ],
)
def test_api_client(requests_mock, base_url):
    api_client = ApiClient(base_url=base_url, api_key="test-key")

    requests_mock.get(
        f"{base_url}/api/v2/version",
        json={"api_version": "2.0.0"},
    )

    resp = api_client.get_version()
    assert resp.json() == {"api_version": "2.0.0"}


@pytest.mark.parametrize(
    "base_url",
    [
        ("http://localhost:8080"),
        ("http://localhost:8080/base"),
    ],
)
def test_list_show_instances(requests_mock, base_url):
    api_client = ApiClient(base_url=base_url, api_key="test-key")

    params = {
        "starts_before": "2026-01-01T00:00:00Z",
        "ends_after": "2026-01-02T00:00:00Z",
    }
    requests_mock.get(
        f"{base_url}/api/v2/show-instances",
        json=[{"id": 1, "show": 2}],
    )

    resp = api_client.list_show_instances(params=params)

    assert resp.json() == [{"id": 1, "show": 2}]
    assert requests_mock.last_request.qs == {
        "starts_before": ["2026-01-01t00:00:00z"],
        "ends_after": ["2026-01-02t00:00:00z"],
    }
