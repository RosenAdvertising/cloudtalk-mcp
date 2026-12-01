"""Regression coverage for every ID-bearing client path call site.

The transport boundary is replaced, so rejected identifiers must fail before
any HTTP call, including a preliminary read in a merge/update operation.
"""

from unittest.mock import Mock

import pytest
import requests

from cloudtalk_mcp.client import CloudTalkClient

CASES = [
    ("get_call", "call_id"),
    ("get_contact", "contact_id"),
    ("update_contact", "contact_id"),
    ("delete_contact", "contact_id"),
]


def client_and_arguments(method, monkeypatch):
    client = object.__new__(CloudTalkClient)
    client.session = requests.Session()
    response = requests.Response()
    response.status_code = 200
    response._content = b'{"id": "normal-id", "success": true}'
    request = Mock(wraps=client._request)
    send = Mock(return_value=response)
    monkeypatch.setattr(client, "_request", request)
    monkeypatch.setattr(client.session, "request", send)
    kwargs = {"first_name": "probe"} if method == "update_contact" else {}
    return client, kwargs, request, send


@pytest.mark.parametrize(("method", "parameter"), CASES)
@pytest.mark.parametrize(
    "value",
    ["", ".", "..", "a/../b", "%2e%2e", "a?b", "a#b", "a\\b", " ", "a\n", None, True],
)
def test_invalid_path_id_never_reaches_transport(method, parameter, value, monkeypatch):
    client, kwargs, request, send = client_and_arguments(method, monkeypatch)
    kwargs[parameter] = value
    with pytest.raises(Exception) as caught:
        getattr(client, method)(**kwargs)
    error = caught.value
    assert parameter in str(error) or getattr(error, "field", None) == parameter
    assert "identifier" in str(error) or "identifier" in getattr(error, "expected", "")
    request.assert_not_called()
    send.assert_not_called()


@pytest.mark.parametrize(("method", "parameter"), CASES)
@pytest.mark.parametrize(
    "value", ["normal-id", "550e8400-e29b-41d4-a716-446655440000", "123", 123]
)
def test_normal_path_id_reaches_transport(method, parameter, value, monkeypatch):
    client, kwargs, request, send = client_and_arguments(method, monkeypatch)
    kwargs[parameter] = value
    getattr(client, method)(**kwargs)
    assert request.called
    assert any(
        call.args[1].rsplit("/", 1)[-1].removesuffix(".json") == str(value)
        for call in send.call_args_list
    )
