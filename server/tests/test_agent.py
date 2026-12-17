"""Agent env validation, Rime Prism MLLM wiring, and the resolved start request.

The start-body tests drive the real SDK session with an httpx MockTransport, so
they show the exact JSON the SDK would send, and where it would send it,
without calling Agora.
"""
import asyncio
import json
import sys

import httpx

import pytest


def _fresh_agent_module():
    sys.modules.pop("agent", None)
    import agent

    return agent


@pytest.mark.parametrize("missing", ["AGORA_APP_ID", "AGORA_APP_CERTIFICATE", "RIME_API_KEY"])
def test_agent_requires_env(fake_env, monkeypatch, missing):
    monkeypatch.delenv(missing, raising=False)
    agent = _fresh_agent_module()
    with pytest.raises(ValueError):
        agent.Agent()


def test_agent_constructs_with_full_env(fake_env):
    agent = _fresh_agent_module()
    instance = agent.Agent()
    assert instance.app_id == "0123456789abcdef0123456789abcdef"
    assert instance.client is not None


def test_start_wires_rime_prism_and_returns_shape(fake_env, monkeypatch):
    agent = _fresh_agent_module()
    captured = {}

    class FakeSession:
        async def start(self):
            return "test-agent-id"

        async def stop(self):
            captured["stopped"] = True

    def fake_create_async_session(self, **kwargs):
        captured["mllm"] = self.mllm
        captured["advanced_features"] = self.advanced_features
        captured["parameters"] = self.parameters
        captured["channel"] = kwargs.get("channel")
        captured["remote_uids"] = kwargs.get("remote_uids")
        return FakeSession()

    from agora_agent.agentkit import Agent as AgoraAgent

    monkeypatch.setattr(AgoraAgent, "create_async_session", fake_create_async_session)

    instance = agent.Agent()
    result = asyncio.run(instance.start(channel_name="ch", agent_uid=111, user_uid=222))

    assert result == {
        "agent_id": "test-agent-id",
        "channel_name": "ch",
        "status": "started",
    }
    # Speech-to-speech: Rime Prism, no cascade, server_vad turn detection.
    mllm = captured["mllm"]
    assert mllm["vendor"] == "rime"
    assert mllm["url"] == "wss://prism.api.rime.ai/v1/realtime"
    assert mllm["api_key"] == "rime-test-key"
    assert mllm["greeting_message"] == agent.DEFAULT_GREETING
    assert mllm["messages"] == [{"role": "system", "content": agent.EMMA_PROMPT}]
    assert mllm["params"] == {"voice": "aurora"}
    assert mllm["turn_detection"] == {"mode": "server_vad"}
    assert captured["advanced_features"] == {"enable_rtm": True}
    assert captured["parameters"]["data_channel"] == "rtm"
    assert captured["parameters"]["mllm_direct_audio"] is True
    assert captured["channel"] == "ch"
    assert captured["remote_uids"] == ["222"]


def _start_and_capture(agent_module):
    """Start through the real SDK session; capture the join request."""
    from agora_agent import Area, AsyncAgora

    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"agent_id": "agent-xyz", "create_ts": 1, "status": "RUNNING"})

    client = AsyncAgora(
        area=Area.US,
        app_id="0123456789abcdef0123456789abcdef",
        app_certificate="fedcba9876543210fedcba9876543210",
        httpx_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    instance = agent_module.Agent(client=client)
    result = asyncio.run(instance.start(channel_name="room-1", agent_uid=1234, user_uid=5678))
    assert len(requests) == 1
    return result, requests[0]


def test_start_sends_rime_prism_to_preview_endpoint(fake_env):
    agent = _fresh_agent_module()
    from agora_agent.agentkit.preview import PREVIEW_API_BASE_URL, PreviewFeatures

    result, request = _start_and_capture(agent)
    assert result == {"agent_id": "agent-xyz", "channel_name": "room-1", "status": "started"}

    # Preview route: preview base URL and the Rime Prism gate.
    assert str(request.url).startswith(PREVIEW_API_BASE_URL)
    assert str(request.url).endswith("/join")
    assert request.headers["agora-feature"] == PreviewFeatures.RIME_PRISM

    body = json.loads(request.content)
    props = body["properties"]
    for stage in ("asr", "llm", "tts"):
        assert stage not in props
    mllm = props["mllm"]
    assert mllm["vendor"] == "rime"
    assert mllm["url"] == "wss://prism.api.rime.ai/v1/realtime"
    assert mllm["api_key"] == "rime-test-key"
    assert mllm["params"] == {"voice": "aurora"}
    assert mllm["turn_detection"] == {"mode": "server_vad"}
    assert mllm["greeting_message"] == agent.DEFAULT_GREETING
    assert mllm["messages"] == [{"role": "system", "content": agent.EMMA_PROMPT}]

    assert props["advanced_features"]["enable_rtm"] is True
    assert props["advanced_features"]["enable_mllm"] is True
    assert props["parameters"]["data_channel"] == "rtm"
    assert props["parameters"]["enable_error_message"] is True
    assert props["parameters"]["enable_metrics"] is True
    assert props["parameters"]["mllm_direct_audio"] is True
    assert props["remote_rtc_uids"] == ["5678"]


def test_dry_run_start_body(fake_env, capsys):
    """Print the resolved start request. Run with: pytest -k dry_run -s"""
    agent = _fresh_agent_module()
    _, request = _start_and_capture(agent)
    body = json.loads(request.content)
    with capsys.disabled():
        print(f"\nPOST {request.url}\nagora-feature: {request.headers['agora-feature']}")
        print(json.dumps(body, indent=2, sort_keys=True))


def test_start_validates_arguments(fake_env, monkeypatch):
    agent = _fresh_agent_module()
    from agora_agent.agentkit import Agent as AgoraAgent

    monkeypatch.setattr(AgoraAgent, "create_async_session", lambda self, **k: None)
    instance = agent.Agent()
    with pytest.raises(ValueError):
        asyncio.run(instance.start(channel_name="", agent_uid=1, user_uid=2))
    with pytest.raises(ValueError):
        asyncio.run(instance.start(channel_name="c", agent_uid=0, user_uid=2))


def test_stop_uses_active_session_then_falls_back(fake_env, monkeypatch):
    agent = _fresh_agent_module()

    class FakeSession:
        def __init__(self):
            self.stopped = False

        async def start(self):
            return "agent-xyz"

        async def stop(self):
            self.stopped = True

    session = FakeSession()
    from agora_agent.agentkit import Agent as AgoraAgent

    monkeypatch.setattr(AgoraAgent, "create_async_session", lambda self, **k: session)
    instance = agent.Agent()

    fallback_calls = []

    class FakePreviewAgents:
        async def stop(self, app_id, agent_id, request_options=None):
            fallback_calls.append((app_id, agent_id, request_options))

    seen_features = []

    def fake_create_preview_session_clients(client, features):
        seen_features.append(list(features))
        return FakePreviewAgents(), None

    monkeypatch.setattr(agent, "create_preview_session_clients", fake_create_preview_session_clients)

    async def production_stop(agent_id):
        raise AssertionError("client.stop_agent must not be used for preview agents")

    monkeypatch.setattr(instance.client, "stop_agent", production_stop)

    asyncio.run(instance.start(channel_name="ch", agent_uid=111, user_uid=222))
    asyncio.run(instance.stop("agent-xyz"))
    assert session.stopped is True
    assert fallback_calls == []

    asyncio.run(instance.stop("unknown-id"))
    assert seen_features == [[agent.PreviewFeatures.RIME_PRISM]]
    assert len(fallback_calls) == 1
    app_id, stopped_id, options = fallback_calls[0]
    assert app_id == instance.app_id
    assert stopped_id == "unknown-id"
    assert options["additional_headers"]["Authorization"].startswith("agora token=")


def _started_mllm(agent, monkeypatch):
    captured = {}

    class FakeSession:
        async def start(self):
            return "id"

    def fake_create_async_session(self, **kwargs):
        captured["mllm"] = self.mllm
        return FakeSession()

    from agora_agent.agentkit import Agent as AgoraAgent

    monkeypatch.setattr(AgoraAgent, "create_async_session", fake_create_async_session)
    asyncio.run(agent.Agent().start(channel_name="ch", agent_uid=1, user_uid=2))
    return captured["mllm"]


def test_voice_from_env(fake_env, monkeypatch):
    monkeypatch.setenv("RIME_VOICE", " custom ")
    mllm = _started_mllm(_fresh_agent_module(), monkeypatch)
    assert mllm["params"] == {"voice": "custom"}


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_voice_uses_default(fake_env, monkeypatch, value):
    monkeypatch.setenv("RIME_VOICE", value)
    mllm = _started_mllm(_fresh_agent_module(), monkeypatch)
    assert mllm["params"] == {"voice": "aurora"}


def test_blank_api_key_is_rejected(fake_env, monkeypatch):
    monkeypatch.setenv("RIME_API_KEY", "   ")
    agent = _fresh_agent_module()
    with pytest.raises(ValueError, match="RIME_API_KEY is required"):
        agent.Agent()
