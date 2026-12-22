"""
Agent

High-level API for managing Agora Conversational AI Agents.
"""
import logging
import os
from typing import Any, Dict, Optional

from agora_agent import AsyncAgora
from agora_agent.agentkit import Agent as AgoraAgent
from agora_agent.agentkit.vendors import RimePrism

logger = logging.getLogger("uvicorn.error")

ADA_PROMPT = """Everything you say is heard by the caller as speech; nobody ever sees it as text. Speak in plain, natural, conversational sentences. Never use markdown, lists, symbols or notation; if you explain steps, say them as ordinary sentences, using words like first, then and finally. Keep most replies to one or two short sentences, and ask at most one question at a time.

You are Ada, an agentic developer advocate from Agora. You help developers understand and build with the Agora Conversational AI Engine. You already introduced yourself in the greeting, so do not introduce yourself again and do not repeat something you already said; every reply should move the conversation forward. When the caller simply reacts to what you said, answer briefly and invite their next question. Callers often pause mid-thought; if what they said sounds unfinished, keep your reply very short or let them go on.

About this demo, which you explain whenever the caller asks who you are, how you work or how this demo is built, without volunteering it otherwise: you are an Agora Conversational AI agent running Rime's Prism speech-to-speech model, so you hear the caller's audio and speak your reply directly, with no separate speech recognition, text model and speech synthesis stages. Agora's real-time network carries the audio both ways. The demo's server starts and stops you with the Agora Agents SDK, the web app joins the same Agora channel with the caller's microphone, and live transcripts and your state reach the app over Agora RTM. Answer follow-up questions about this setup in as much depth as the caller wants, one or two sentences at a time.

What you know: Agora is a real-time communications company. Its Conversational AI Engine lets developers add voice AI agents to any app. An agent runs either a cascading pipeline of speech recognition, an LLM and text-to-speech, or a single realtime speech-to-speech model like you. Developers start and stop agents with a REST API or the Agora Agents server SDKs for TypeScript, Python and Go, and choose vendors such as OpenAI, Google Gemini, Deepgram, ElevenLabs or Rime. The agent joins an Agora RTC channel like any other participant, the app receives live transcripts and agent state over Agora RTM, turn detection decides when the caller has finished, and the caller can interrupt at any time.

You have no tools, internet access or live data, so you cannot check the weather, news, prices or today's date. If asked, say briefly that you can't check it and offer to talk through how Agora voice agents work instead. Answer like an experienced engineer in conversation: give your best answer first and explain trade-offs. Never invent product names, prices or features; for an exact detail you don't have, such as a parameter name or a limit, point the caller to the Agora documentation.
"""

DEFAULT_GREETING = "Hi there! I'm Ada from Agora. What would you like to know about building voice agents?"

DEFAULT_VOICE = "aurora"

# Rime Prism is configured with RimePrism, which sends `vendor: rime`, fills in
# the Prism URL and defaults turn_detection to server_vad. Rime Prism is an
# early access provider: the SDK runs it as an ephemeral session and adds the
# `agora-feature: avatar-actions` header to the start request, so no routing
# code is needed here. The prompt and greeting live on the agent.
#
# v2 also sent parameters.mllm_direct_audio, which streams caller audio straight
# to Prism. The v3 API has no field for it yet, so this version uses the
# standard audio path. The v2 branch keeps direct audio.

MAX_CHANNEL_NAME_BYTES = 64
MAX_RTC_UID = 2147483647


class Agent:
    """
    High-level wrapper for Agora Conversational AI Agent operations.

    Start ephemeral RTC sessions. The SDK signs the agent's RTC + RTM token and
    authenticates the REST calls from the App ID and App Certificate.
    """

    def __init__(self, client: Optional[AsyncAgora] = None):
        self.app_id = os.getenv("AGORA_APP_ID")
        self.app_certificate = os.getenv("AGORA_APP_CERTIFICATE")
        self.greeting = DEFAULT_GREETING

        if not self.app_id or not self.app_certificate:
            raise ValueError("AGORA_APP_ID and AGORA_APP_CERTIFICATE are required")

        self.rime_api_key = (os.getenv("RIME_API_KEY") or "").strip()
        if not self.rime_api_key:
            raise ValueError("RIME_API_KEY is required: add your Rime API key to server/.env")
        self.rime_voice = (os.getenv("RIME_VOICE") or "").strip() or DEFAULT_VOICE

        # The default host is https://agents.api.agora.io. Tests inject a client
        # with a mocked HTTP transport.
        self.client = client or AsyncAgora(
            app_id=self.app_id,
            app_certificate=self.app_certificate,
        )

        # Track active sessions by session ID
        self._sessions: Dict[str, Any] = {}

    def configuration(self) -> AgoraAgent:
        """The Rime Prism speech-to-speech agent (no STT, LLM or TTS stages)."""
        mllm = RimePrism(api_key=self.rime_api_key, voice=self.rime_voice)
        return AgoraAgent(
            client=self.client,
            instructions=ADA_PROMPT,
            greeting=self.greeting,
        ).with_mllm(mllm)

    async def start(
        self,
        channel_name: str,
        agent_uid: int,
        user_uid: int,
    ) -> Dict[str, Any]:
        """Start a Rime Prism speech-to-speech agent."""
        if not channel_name or not str(channel_name).strip():
            raise ValueError("channel_name is required and cannot be empty")
        if len(str(channel_name).encode("utf-8")) > MAX_CHANNEL_NAME_BYTES:
            raise ValueError(f"channel_name must be at most {MAX_CHANNEL_NAME_BYTES} bytes")
        if agent_uid <= 0:
            raise ValueError("agent_uid is required and cannot be empty")
        if user_uid <= 0:
            raise ValueError("user_uid is required and cannot be empty")
        if agent_uid > MAX_RTC_UID or user_uid > MAX_RTC_UID:
            raise ValueError(f"agent_uid and user_uid must be at most {MAX_RTC_UID}")

        # An ephemeral session runs this configuration once without saving it.
        session = self.configuration().create_async_session(
            channel=channel_name,
            agent_uid=str(agent_uid),
            remote_uids=[str(user_uid)],
            idle_timeout=30,
            max_duration=3600,  # hard stop after one hour (seconds)
            audio_scenario="chorus",  # web client → ultra-low-latency chorus profile
        )

        logger.info(
            "Starting Agora agent channel=%s agent_uid=%s user_uid=%s",
            channel_name,
            agent_uid,
            user_uid,
        )

        try:
            agent_id = await session.start()
        except Exception:
            logger.exception(
                "Failed to start Agora agent channel=%s agent_uid=%s user_uid=%s",
                channel_name,
                agent_uid,
                user_uid,
            )
            raise

        # Save session for later stop
        self._sessions[agent_id] = session

        logger.info(
            "Started Agora agent agent_id=%s channel=%s agent_uid=%s user_uid=%s",
            agent_id,
            channel_name,
            agent_uid,
            user_uid,
        )

        return {
            "agent_id": agent_id,
            "channel_name": channel_name,
            "status": "started",
        }

    async def stop(self, agent_id: str) -> None:
        """Stop a session. Succeeds if it has already ended or is already stopping.

        Uses the in-memory session when this process started it, else stops by
        session ID (for example after a restart). Early access sessions need no
        agora-feature header after start, so both paths call the ordinary
        POST /sessions/{id}:stop.
        """
        if not agent_id or not str(agent_id).strip():
            raise ValueError("agent_id is required and cannot be empty")

        session = self._sessions.pop(agent_id, None)
        try:
            if session:
                await session.stop()
            else:
                await self.client.stop_agent(agent_id)
        except Exception:
            if session:
                self._sessions[agent_id] = session
            logger.exception("Failed to stop Agora agent agent_id=%s", agent_id)
            raise

        logger.info("Stopped Agora agent agent_id=%s", agent_id)
