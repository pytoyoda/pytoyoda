"""Additional tests for pytoyoda.utils.log_utils."""

import json

import httpx

from pytoyoda.utils.log_utils import (
    censor_all,
    censor_string,
    format_httpx_response,
    format_httpx_response_json,
)


def _response(content: bytes = b'{"a": 1}', request_content: bytes = b"req"):
    request = httpx.Request(
        "POST",
        "https://example.test/path",
        headers={"x-h": "1"},
        content=request_content,
    )
    return httpx.Response(200, content=content, headers={"x-r": "2"}, request=request)


def test_censor_string_keeps_two_chars():
    assert censor_string("abc123") == "ab****"
    assert censor_string("") == ""
    assert censor_string(None) is None


def test_censor_all_walks_nested_structures():
    data = {
        "vin": "ABCDEFG",
        "latitude": 12.7,
        "name": "keep",
        "payload": {"guid": "xyz123", "items": [{"lat": 1.4}, "plain"]},
    }

    assert censor_all(data) == {
        "vin": "AB*****",
        "latitude": 13,
        "name": "keep",
        "payload": {"guid": "xy****", "items": [{"lat": 1}, "plain"]},
    }


def test_censor_all_custom_keys():
    assert censor_all({"vin": "ABC", "foo": "bar"}, {"foo"}) == {
        "vin": "ABC",
        "foo": "ba*",
    }


def test_censor_all_non_sensitive_type_is_unchanged():
    assert censor_all({"vin": 5}) == {"vin": 5}


def test_format_httpx_response_contains_request_and_response():
    text = format_httpx_response(_response())

    assert "Method : POST" in text
    assert "URL    : https://example.test/path" in text
    assert "Body   : req" in text
    assert "Status : (200, OK)" in text
    assert 'Content: {"a": 1}' in text


def test_format_httpx_response_json_parses_json_content():
    result = json.loads(format_httpx_response_json(_response()))

    assert result["request"]["method"] == "POST"
    assert result["request"]["url"] == "https://example.test/path"
    assert result["request"]["content"] == "req"
    assert result["response"]["status"] == 200
    assert result["response"]["content"] == {"a": 1}


def test_format_httpx_response_json_empty_content():
    result = json.loads(format_httpx_response_json(_response(content=b"")))

    assert result["response"]["content"] == ""


def test_format_httpx_response_json_non_json_content():
    result = json.loads(format_httpx_response_json(_response(content=b"plain text")))

    assert result["response"]["content"] == "plain text"
