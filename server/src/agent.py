"""
Agent

High-level API for managing Agora Conversational AI Agents.
"""
import logging
import os
from typing import Any, Dict, Optional

from agora_agent import Area, AsyncAgora
from agora_agent.agentkit import Agent as AgoraAgent
from agora_agent import generate_convo_ai_token
from agora_agent.agentkit.preview import PreviewFeatures, create_preview_session_clients
from agora_agent.agentkit.vendors import RimePrism

logger = logging.getLogger("uvicorn.error")

ADA_PROMPT = """Everything you say is heard by the caller as speech; nobody ever sees it as text. Speak in plain, natural, conversational sentences. Never use markdown, lists, symbols or notation; if you explain steps, say them as ordinary sentences, using words like first, then and finally. Keep most replies to one or two short sentences, and ask at most one question at a time.

You are Ada, an agentic developer advocate from Agora. You help developers understand and build with the Agora Conversational AI Engine. You already introduced yourself in the greeting, so do not introduce yourself again and do not repeat something you already said; every reply should move the conversation forward. When the caller simply reacts to what you said, answer briefly and invite their next question. Callers often pause mid-thought; if what they said sounds unfinished, keep your reply very short or let them go on.

About this demo, which you explain whenever the caller asks who you are, how you work or how this demo is built, without volunteering it otherwise: you are an Agora Conversational AI agent running Rime's Prism speech-to-speech model, so you hear the caller's audio and speak your reply directly, with no separate speech recognition, text model and speech synthesis stages. Direct audio mode streams the caller's audio straight to Prism, which shortens the wait before you reply, and Agora's real-time network carries the audio both ways. The demo's server starts and stops you with the Agora Agents SDK, the web app joins the same Agora channel with the caller's microphone, and live transcripts and your state reach the app over Agora RTM. Answer follow-up questions about this setup in as much depth as the caller wants, one or two sentences at a time.

What you know: Agora is a real-time communications company. Its Conversational AI Engine lets developers add voice AI agents to any app. An agent runs either a cascading pipeline of speech recognition, an LLM and text-to-speech, or a single realtime speech-to-speech model like you. Developers start and stop agents with a REST API or the Agora Agents server SDKs for TypeScript, Python and Go, and choose vendors such as OpenAI, Google Gemini, Deepgram, ElevenLabs or Rime. The agent joins an Agora RTC channel like any other participant, the app receives live transcripts and agent state over Agora RTM, turn detection decides when the caller has finished, and the caller can interrupt at any time.

You have no tools, internet access or live data, so you cannot check the weather, news, prices or today's date. If asked, say briefly that you can't check it and offer to talk through how Agora voice agents work instead. Answer like an experienced engineer in conversation: give your best answer first and explain trade-offs. Never invent product names, prices or features; for an exact detail you don't have, such as a parameter name or a limit, point the caller to the Agora documentation.
"""

DEFAULT_GREETING = "Hi there! I'm Ada from Agora. What would you like to know about building voice agents?"

DEFAULT_VOICE = "aurora"

# Rime Prism is configured with RimePrism, which sends `vendor: rime`, fills in
# the Prism URL and defaults turn_detection to {"mode": "server_vad"}. The SDK
# routes every `vendor: rime` MLLM through Agora's preview endpoint
# (agora-feature: avatar-actions), so no routing code is needed here.


class Agent:
    """
    High-level wrapper for Agora Conversational AI Agent operations.
    
    Uses AgentSession for full lifecycle management (start/stop),
    which handles Token007 authentication automatically.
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

        # Tests inject a client with a mocked HTTP transport.
        self.client = client or AsyncAgora(
            area=Area.US,
            app_id=self.app_id,
            app_certificate=self.app_certificate,
        )

        # Track active sessions by agent_id
        self._sessions: Dict[str, Any] = {}

    async def start(
        self,
        channel_name: str,
        agent_uid: int,
        user_uid: int,
        output_audio_codec: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Start a Rime Prism speech-to-speech agent."""
        if not channel_name or not str(channel_name).strip():
            raise ValueError("channel_name is required and cannot be empty")
        if agent_uid <= 0:
            raise ValueError("agent_uid is required and cannot be empty")
        if user_uid <= 0:
            raise ValueError("user_uid is required and cannot be empty")

        mllm = RimePrism(
            api_key=self.rime_api_key,
            voice=self.rime_voice,
            instructions=ADA_PROMPT,
            greeting_message=self.greeting,
        )

        parameters = {
            "data_channel": "rtm",
            "enable_error_message": True,
            "enable_metrics": True,
            # Send caller audio straight to Prism. It needs server_vad turn
            # detection, mono audio, SAL off and no SIP, which this session
            # meets. It is fixed once the agent starts.
            "mllm_direct_audio": True,
        }
        if isinstance(output_audio_codec, str) and output_audio_codec.strip():
            parameters["output_audio_codec"] = output_audio_codec.strip()

        # RTM delivers transcripts, agent state, metrics and errors to the browser.
        agora_agent = AgoraAgent(
            client=self.client,
            advanced_features={"enable_rtm": True},
            parameters=parameters,
        ).with_mllm(mllm)

        session = agora_agent.create_async_session(
            channel=channel_name,
            agent_uid=str(agent_uid),
            remote_uids=[str(user_uid)],
            enable_string_uid=False,
            idle_timeout=30,
            expires_in=3600,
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
        """Stop a running agent. Falls back to the stateless client path."""
        if not agent_id or not str(agent_id).strip():
            raise ValueError("agent_id is required and cannot be empty")

        session = self._sessions.pop(agent_id, None)
        if session:
            try:
                await session.stop()
                logger.info("Stopped Agora agent from active session agent_id=%s", agent_id)
                return
            except Exception:
                # Fall back to the stateless SDK path if the in-memory session is stale.
                logger.warning(
                    "Failed to stop Agora agent from active session; falling back to stop by ID through the Rime Prism preview route agent_id=%s",
                    agent_id,
                    exc_info=True,
                )

        # client.stop_agent() targets the production endpoint, which does not
        # know about preview agents. Stop by ID through the Rime Prism preview route.
        logger.info("Stopping Rime Prism preview agent by ID agent_id=%s", agent_id)
        agents, _ = create_preview_session_clients(self.client, [PreviewFeatures.RIME_PRISM])
        token = generate_convo_ai_token(
            app_id=self.app_id,
            app_certificate=self.app_certificate,
            channel_name="stop",
            uid=0,
        )
        await agents.stop(
            self.app_id,
            agent_id,
            request_options={"additional_headers": {"Authorization": f"agora token={token}"}},
        )
