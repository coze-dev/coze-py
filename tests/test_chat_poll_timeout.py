import json

import httpx
import pytest

import cozepy.chat as chat_module
from cozepy import ChatStatus, Coze, CozeAPIError, Message, SyncHTTPClient, TokenAuth

BOT_ID = "740000000000000001"
CONVERSATION_ID = "740000000000000002"
CHAT_ID = "740000000000000003"


class PollClock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class PollTransport:
    def __init__(self, initial_status=ChatStatus.IN_PROGRESS, cancel_error=None):
        self.initial_status = initial_status
        self.cancel_error = cancel_error
        self.cancel_attempted = False
        self.requests = []

    def chat_response(self, status, logid):
        data = {
            "id": CHAT_ID,
            "conversation_id": CONVERSATION_ID,
            "bot_id": BOT_ID,
            "status": status.value,
            "created_at": 1000,
        }
        if status == ChatStatus.COMPLETED:
            data["completed_at"] = 1002
        return httpx.Response(200, json={"code": 0, "data": data}, headers={"X-TT-Logid": logid})

    def __call__(self, request):
        assert request.url.host == "127.0.0.1"
        assert request.url.port == 1
        self.requests.append(request)

        if request.url.path == "/v3/chat":
            assert request.method == "POST"
            assert request.url.params["conversation_id"] == CONVERSATION_ID
            body = json.loads(request.content)
            assert body["bot_id"] == BOT_ID
            assert body["stream"] is False
            assert body["additional_messages"][0]["content"] == "Please reply."
            return self.chat_response(self.initial_status, "create-logid")

        if request.url.path == "/v3/chat/retrieve":
            assert request.method == "POST"
            assert request.url.params["conversation_id"] == CONVERSATION_ID
            assert request.url.params["chat_id"] == CHAT_ID
            status = ChatStatus.COMPLETED if self.cancel_attempted else ChatStatus.IN_PROGRESS
            return self.chat_response(status, "retrieve-logid")

        if request.url.path == "/v3/chat/cancel":
            assert request.method == "POST"
            assert json.loads(request.content) == {"conversation_id": CONVERSATION_ID, "chat_id": CHAT_ID}
            self.cancel_attempted = True
            if self.cancel_error is not None:
                return httpx.Response(
                    200,
                    json={"code": self.cancel_error, "msg": "Cancellation rejected"},
                    headers={"X-TT-Logid": "cancel-error-logid"},
                )
            return self.chat_response(ChatStatus.CANCELED, "cancel-logid")

        if request.url.path == "/v3/chat/message/list":
            assert request.method == "GET"
            assert request.url.params["conversation_id"] == CONVERSATION_ID
            assert request.url.params["chat_id"] == CHAT_ID
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": [{"role": "assistant", "type": "answer", "content": "Finished.", "content_type": "text"}],
                },
                headers={"X-TT-Logid": "messages-logid"},
            )

        raise AssertionError("Unexpected request: {} {}".format(request.method, request.url.path))


def poll(monkeypatch, transport, clock):
    monkeypatch.setattr(chat_module, "time", clock)
    with SyncHTTPClient(transport=httpx.MockTransport(transport), trust_env=False) as http_client:
        coze = Coze(auth=TokenAuth(token="test-token"), base_url="http://127.0.0.1:1", http_client=http_client)
        return coze.chat.create_and_poll(
            bot_id=BOT_ID,
            user_id="test-user",
            conversation_id=CONVERSATION_ID,
            additional_messages=[Message.build_user_question_text("Please reply.")],
            poll_timeout=1,
        )


def request_paths(transport):
    return [request.url.path for request in transport.requests]


def test_poll_timeout_returns_successful_cancellation_chat(monkeypatch):
    clock = PollClock()
    transport = PollTransport()

    result = poll(monkeypatch, transport, clock)

    assert result.chat.status == ChatStatus.CANCELED
    assert result.chat.id == CHAT_ID
    assert result.chat.conversation_id == CONVERSATION_ID
    assert result.chat.response.logid == "cancel-logid"
    assert result.messages is None
    assert clock.sleeps == [1, 1]
    assert request_paths(transport) == ["/v3/chat", "/v3/chat/retrieve", "/v3/chat/retrieve", "/v3/chat/cancel"]


def test_poll_timeout_preserves_completed_chat_when_cancel_loses_race(monkeypatch):
    clock = PollClock()
    transport = PollTransport(cancel_error=4104)

    result = poll(monkeypatch, transport, clock)

    assert result.chat.status == ChatStatus.COMPLETED
    assert result.chat.response.logid == "retrieve-logid"
    assert result.messages[0].content == "Finished."
    assert clock.sleeps == [1, 1]
    assert request_paths(transport) == [
        "/v3/chat",
        "/v3/chat/retrieve",
        "/v3/chat/retrieve",
        "/v3/chat/cancel",
        "/v3/chat/retrieve",
        "/v3/chat/message/list",
    ]


def test_poll_returns_immediately_completed_chat_and_messages(monkeypatch):
    clock = PollClock()
    transport = PollTransport(initial_status=ChatStatus.COMPLETED)

    result = poll(monkeypatch, transport, clock)

    assert result.chat.status == ChatStatus.COMPLETED
    assert result.chat.response.logid == "create-logid"
    assert result.messages[0].content == "Finished."
    assert clock.sleeps == []
    assert request_paths(transport) == ["/v3/chat", "/v3/chat/message/list"]


def test_poll_timeout_propagates_other_cancellation_errors(monkeypatch):
    clock = PollClock()
    transport = PollTransport(cancel_error=4000)

    with pytest.raises(CozeAPIError) as error:
        poll(monkeypatch, transport, clock)

    assert error.value.code == 4000
    assert error.value.logid == "cancel-error-logid"
    assert clock.sleeps == [1, 1]
    assert request_paths(transport) == ["/v3/chat", "/v3/chat/retrieve", "/v3/chat/retrieve", "/v3/chat/cancel"]
