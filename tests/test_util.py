import os
from typing import Any, AsyncIterator, List, Optional

import httpx
import pytest

from cozepy import COZE_COM_BASE_URL
from cozepy.bots import BotMode
from cozepy.enterprises.members import EnterpriseMember, EnterpriseMemberRole
from cozepy.model import HTTPResponse
from cozepy.util import anext, base64_encode_string, dump_exclude_none, http_base_url_to_ws, random_hex, remove_url_trailing_slash


class ListAsyncIterator:
    def __init__(self, lst: List[Any]):
        self.lst = lst
        self.index = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.index >= len(self.lst):
            raise StopAsyncIteration
        value = self.lst[self.index]
        self.index += 1
        return value


def to_async_iterator(lst: List[Any]) -> AsyncIterator:
    return ListAsyncIterator(lst)


def test_base64_encode_string():
    assert "aGk=" == base64_encode_string("hi")


@pytest.mark.asyncio
async def test_anext():
    async_iterator = to_async_iterator(["mock"])
    assert "mock" == await anext(async_iterator)

    with pytest.raises(StopAsyncIteration):
        await anext(async_iterator)


def test_remove_url_trailing_slash():
    assert remove_url_trailing_slash(None) is None
    assert remove_url_trailing_slash(COZE_COM_BASE_URL) == COZE_COM_BASE_URL
    assert remove_url_trailing_slash(COZE_COM_BASE_URL + "/") == COZE_COM_BASE_URL
    assert remove_url_trailing_slash(COZE_COM_BASE_URL + "//") == COZE_COM_BASE_URL
    assert remove_url_trailing_slash(COZE_COM_BASE_URL + "///") == COZE_COM_BASE_URL


def logid_key():
    return "x-tt-logid"


def read_file(path: str):
    current_dir = os.path.dirname(os.path.abspath(__file__))
    file_path = os.path.join(current_dir, path)

    with open(file_path, "r", encoding="utf-8") as file:
        content = file.read()
    return content


def mock_response(content: Optional[str] = None) -> HTTPResponse:
    if content:
        return HTTPResponse(httpx.Response(200, content=content, headers={logid_key(): random_hex(10)}))
    return HTTPResponse(httpx.Response(200, headers={logid_key(): random_hex(10)}))


def test_dump_exclude_none():
    # simple
    assert int(1) == dump_exclude_none(1)
    assert "test" == dump_exclude_none("test")
    assert "enterprise_admin" == dump_exclude_none(EnterpriseMemberRole.ENTERPRISE_ADMIN)
    assert int(1) == dump_exclude_none(BotMode.MULTI_AGENT)
    assert {"role": "enterprise_admin", "user_id": "1"} == dump_exclude_none(
        EnterpriseMember(user_id="1", role=EnterpriseMemberRole.ENTERPRISE_ADMIN)
    )
    # dict
    assert {"a": 1} == dump_exclude_none({"a": 1})
    assert {"a": 1} == dump_exclude_none({"a": 1, "b": None})
    # dict of dict
    assert {"a": {"b": 1}} == dump_exclude_none({"a": {"b": 1}})
    assert {"a": {"role": "enterprise_admin", "user_id": "1"}} == dump_exclude_none(
        {"a": EnterpriseMember(user_id="1", role=EnterpriseMemberRole.ENTERPRISE_ADMIN)}
    )
    assert [{"a": {"role": "enterprise_admin", "user_id": "1"}}] == dump_exclude_none(
        [{"a": EnterpriseMember(user_id="1", role=EnterpriseMemberRole.ENTERPRISE_ADMIN)}]
    )
    # list
    assert [1] == dump_exclude_none([1])
    assert dump_exclude_none(None) is None


def test_http_base_url_to_ws():
    assert http_base_url_to_ws("https://api.coze.com") == "wss://ws.coze.com"
    assert http_base_url_to_ws("https://api.coze.cn") == "wss://ws.coze.cn"
    assert http_base_url_to_ws("https://api-foo.example.com") == "wss://ws-foo.example.com"
    # matching text in the path is left alone and does not block the host rewrite
    assert http_base_url_to_ws("https://api.coze.com/api-v1/chat") == "wss://ws.coze.com/api-v1/chat"
    assert http_base_url_to_ws("https://example.com/api.coze.com") == "wss://example.com/api.coze.com"
    assert http_base_url_to_ws("https://api.coze.com:8443/v1") == "wss://ws.coze.com:8443/v1"
