"""
Phantom AI Service
Connects to the Go engine via WebSocket and handles:
- Audio capture and real-time transcription
- Personality profile management
- LLM orchestration (prompt building + API calls)
- Context/memory management
"""

import asyncio
import json
import logging
import signal
import sys
import threading
import time

import websockets

from audio.capture import AudioCapture
from audio.transcriber import Transcriber
from llm.client import LLMClient
from llm.prompt_builder import build_system_prompt, build_user_message
from personality.engine import PersonalityEngine

logging.basicConfig(
    level=logging.INFO,
    format="[AI Service] %(asctime)s %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("phantom-ai")

# IPC config
IPC_HOST = "127.0.0.1"
IPC_PORT = 9723
IPC_URL = f"ws://{IPC_HOST}:{IPC_PORT}/ws"


class PhantomAIService:
    """Main AI service that communicates with the Go engine."""

    def __init__(self):
        self.ws = None
        self.running = False
        self.handlers = {
            "ping": self.handle_ping,
            "init.config": self.handle_init_config,
            "transcript.segment": self.handle_transcript,
            "screen.frame": self.handle_screen_frame,
            "suggestion.request": self.handle_suggestion_request,
            "profile.switch": self.handle_profile_switch,
            "briefing.load": self.handle_briefing_load,
            "mode.change": self.handle_mode_change,
            "interview.start": self.handle_interview_start,
            "interview.submit": self.handle_interview_submit,
        }

        # Audio pipeline
        self.audio_capture = AudioCapture()
        self.transcriber = Transcriber(model_size="base", device="auto")
        self._audio_thread = None
        self._audio_enabled = False

        # Personality engine
        self.personality = PersonalityEngine()

        # LLM state
        self.llm_client: LLMClient | None = None
        self.active_voice_guide: str = "Respond naturally. No personality profile loaded yet."
        self.active_briefing: str | None = None

        # Conversation transcript buffer (last 100 segments)
        self.transcript_buffer: list[dict] = []

    async def connect(self):
        """Connect to the Go engine's WebSocket server."""
        while self.running:
            try:
                logger.info(f"Connecting to Go engine at {IPC_URL}...")
                async with websockets.connect(IPC_URL) as ws:
                    self.ws = ws
                    logger.info("Connected to Go engine")
                    await self.send("status", {"status": "ready", "service": "phantom-ai"})
                    await self.listen(ws)
            except ConnectionRefusedError:
                logger.warning("Go engine not available, retrying in 3s...")
                await asyncio.sleep(3)
            except websockets.exceptions.ConnectionClosed:
                logger.warning("Connection lost, reconnecting in 3s...")
                self.ws = None
                await asyncio.sleep(3)
            except Exception as e:
                logger.error(f"Unexpected error: {e}, retrying in 5s...")
                self.ws = None
                await asyncio.sleep(5)

    async def listen(self, ws):
        """Listen for messages from the Go engine."""
        async for raw_message in ws:
            try:
                message = json.loads(raw_message)
                msg_type = message.get("type", "")
                payload = message.get("payload", {})

                handler = self.handlers.get(msg_type)
                if handler:
                    await handler(payload)
                else:
                    logger.warning(f"No handler for message type: {msg_type}")
            except json.JSONDecodeError:
                logger.error(f"Invalid JSON received: {raw_message[:100]}")

    async def send(self, msg_type: str, payload: dict):
        """Send a message to the Go engine."""
        if self.ws is None:
            logger.error("Cannot send — not connected")
            return

        message = json.dumps({"type": msg_type, "payload": payload})
        await self.ws.send(message)

    # --- Audio Pipeline ---

    def _load_transcription_model(self):
        """Load the Whisper model (called once at startup)."""
        logger.info("Loading transcription model...")
        if self.transcriber.load():
            logger.info("Transcription model ready")
        else:
            logger.error("Failed to load transcription model")

    def _audio_processing_loop(self):
        """Background thread for audio processing."""
        logger.info("Audio processing thread started")

        while self._audio_enabled and self.running:
            chunk_data = self.audio_capture.get_chunk(timeout=1.0)
            if chunk_data is None:
                continue

            source, audio = chunk_data
            segments = self.transcriber.transcribe(audio)

            if segments:
                for seg in segments:
                    transcript_entry = {
                        "speaker": source,
                        "text": seg["text"],
                        "start": seg["start"],
                        "end": seg["end"],
                        "confidence": seg["confidence"],
                        "timestamp": time.time(),
                    }

                    self.transcript_buffer.append(transcript_entry)
                    if len(self.transcript_buffer) > 100:
                        self.transcript_buffer = self.transcript_buffer[-100:]

                    if self.ws:
                        asyncio.run_coroutine_threadsafe(
                            self.send("transcript.segment", transcript_entry),
                            self._loop,
                        )

        logger.info("Audio processing thread stopped")

    def start_audio(self):
        """Start the audio capture and processing pipeline."""
        if self._audio_enabled:
            return

        self._audio_enabled = True
        results = self.audio_capture.start(loopback=True, microphone=True)
        logger.info(f"Audio capture started — loopback: {results['loopback']}, mic: {results['microphone']}")

        if not results["loopback"] and not results["microphone"]:
            logger.error("No audio sources available!")
            self._audio_enabled = False
            return

        self._audio_thread = threading.Thread(target=self._audio_processing_loop, daemon=True)
        self._audio_thread.start()

    def stop_audio(self):
        """Stop the audio capture and processing pipeline."""
        self._audio_enabled = False
        self.audio_capture.stop()
        if self._audio_thread:
            self._audio_thread.join(timeout=3.0)
            self._audio_thread = None
        logger.info("Audio pipeline stopped")

    # --- Message Handlers ---

    async def handle_ping(self, payload: dict):
        await self.send("pong", {"status": "ok"})

    async def handle_init_config(self, payload: dict):
        """Initialize LLM client and voice guide from Go's startup config."""
        provider = payload.get("provider", "anthropic")
        api_key = payload.get("api_key", "")
        model = payload.get("model", "claude-sonnet-4-20250514")
        max_tokens = payload.get("max_tokens", 1024)
        voice_guide = payload.get("voice_guide", "")

        if voice_guide:
            self.active_voice_guide = voice_guide
            logger.info("Voice guide loaded from init config")

        self.llm_client = LLMClient(
            provider=provider,
            api_key=api_key,
            model=model,
            max_tokens=max_tokens,
        )

        status = "ready" if self.llm_client.is_ready else "no_api_key"
        await self.send("status", {"status": status, "llm": status})
        logger.info(f"LLM initialized: {status}")

    async def handle_transcript(self, payload: dict):
        speaker = payload.get("speaker", "unknown")
        text = payload.get("text", "")
        logger.info(f"Transcript [{speaker}]: {text}")

    async def handle_screen_frame(self, payload: dict):
        logger.info("Received screen frame")

    async def handle_suggestion_request(self, payload: dict):
        """Generate LLM suggestions and send back to Go."""
        rephrase = payload.get("rephrase", False)

        if not self.llm_client or not self.llm_client.is_ready:
            logger.warning("Suggestion requested but LLM not ready")
            await self.send("suggestion.result", {
                "error": "LLM not configured — add api_key to ~/.phantom/phantom.toml",
                "suggestions": [],
            })
            return

        logger.info(f"Generating suggestions (rephrase={rephrase}, transcript_len={len(self.transcript_buffer)})")

        system_prompt = build_system_prompt(self.active_voice_guide)
        user_message = build_user_message(
            self.transcript_buffer,
            briefing=self.active_briefing,
            rephrase=rephrase,
        )

        # Run the synchronous LLM call in a thread so we don't block the event loop
        loop = asyncio.get_event_loop()
        suggestions = await loop.run_in_executor(
            None,
            self.llm_client.generate_suggestions,
            system_prompt,
            user_message,
        )

        if suggestions:
            logger.info(f"Generated {len(suggestions)} suggestions")
            await self.send("suggestion.result", {
                "suggestions": [{"text": s, "index": i} for i, s in enumerate(suggestions)],
            })
        else:
            logger.warning("LLM returned no suggestions")
            await self.send("suggestion.result", {
                "error": "No suggestions generated — check LLM API key and model config",
                "suggestions": [],
            })

    async def handle_profile_switch(self, payload: dict):
        profile_name = payload.get("name", "default")
        voice_guide = payload.get("voice_guide", "")

        if voice_guide:
            self.active_voice_guide = voice_guide
            logger.info(f"Profile switched to '{profile_name}' — voice guide updated")
        else:
            logger.warning(f"Profile switch to '{profile_name}' had no voice guide")

    async def handle_briefing_load(self, payload: dict):
        content = payload.get("content", "")
        self.active_briefing = content if content else None
        logger.info(f"Briefing {'loaded' if self.active_briefing else 'cleared'}")

    async def handle_mode_change(self, payload: dict):
        mode = payload.get("mode", "")
        enabled = payload.get("enabled", False)
        logger.info(f"Mode change: {mode} = {enabled}")

        if mode == "audio":
            if enabled:
                self.start_audio()
            else:
                self.stop_audio()

    async def handle_interview_start(self, payload: dict):
        """Send interview questions to the frontend."""
        logger.info("Interview requested — sending questions")
        questions = self.personality.get_interview_questions()
        await self.send("interview.questions", {"questions": questions})

    async def handle_interview_submit(self, payload: dict):
        """Process completed interview answers and generate profile."""
        profile_name = payload.get("profile_name", "default")
        answers = payload.get("answers", {})

        logger.info(f"Processing interview for profile '{profile_name}' ({len(answers)} answers)")

        raw_profile = self.personality.analyze_interview(answers)
        voice_guide = self.personality.generate_voice_guide(profile_name, raw_profile)

        logger.info(f"Generated voice guide for '{profile_name}'")

        # Activate immediately so suggestions use the new profile
        self.active_voice_guide = voice_guide

        await self.send("interview.result", {
            "profile_name": profile_name,
            "voice_guide": voice_guide,
            "raw_data": json.dumps(raw_profile),
        })

    async def run(self):
        """Start the AI service."""
        self.running = True
        self._loop = asyncio.get_event_loop()

        logger.info("Phantom AI Service starting...")

        model_thread = threading.Thread(target=self._load_transcription_model, daemon=True)
        model_thread.start()

        devices = self.audio_capture.get_devices()
        logger.info(f"Default input device: {devices.get('default_input', 'None')}")
        if devices["loopback_candidates"]:
            for dev in devices["loopback_candidates"]:
                logger.info(f"Loopback candidate: [{dev['index']}] {dev['name']}")
        else:
            logger.warning("No WASAPI loopback devices found")
            logger.info("System audio capture may require a virtual audio cable (e.g., VB-CABLE)")

        await self.connect()

    def stop(self):
        """Stop the AI service."""
        self.running = False
        self.stop_audio()
        logger.info("Phantom AI Service stopping...")


def main():
    service = PhantomAIService()

    def signal_handler(sig, frame):
        service.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)

    try:
        asyncio.run(service.run())
    except KeyboardInterrupt:
        service.stop()


if __name__ == "__main__":
    main()
