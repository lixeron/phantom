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

logging.basicConfig(
    level=logging.INFO,
    format="[AI Service] %(asctime)s %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("phantom-ai")

# IPC config — must match Go engine's config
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
            "transcript.segment": self.handle_transcript,
            "screen.frame": self.handle_screen_frame,
            "suggestion.request": self.handle_suggestion_request,
            "profile.switch": self.handle_profile_switch,
            "briefing.load": self.handle_briefing_load,
            "mode.change": self.handle_mode_change,
        }

        # Audio pipeline
        self.audio_capture = AudioCapture()
        self.transcriber = Transcriber(model_size="base", device="auto")
        self._audio_thread = None
        self._audio_enabled = False

        # Conversation transcript buffer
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
            logger.error("Failed to load transcription model — transcription will be unavailable")

    def _audio_processing_loop(self):
        """
        Background thread that pulls audio chunks from the capture queue
        and runs them through the transcriber.
        Results are sent back to the main async loop for WebSocket delivery.
        """
        logger.info("Audio processing thread started")

        while self._audio_enabled and self.running:
            chunk_data = self.audio_capture.get_chunk(timeout=1.0)
            if chunk_data is None:
                continue

            source, audio = chunk_data

            # Transcribe
            segments = self.transcriber.transcribe(audio)

            if segments:
                for seg in segments:
                    transcript_entry = {
                        "speaker": source,  # "system" or "user"
                        "text": seg["text"],
                        "start": seg["start"],
                        "end": seg["end"],
                        "confidence": seg["confidence"],
                        "timestamp": time.time(),
                    }

                    # Add to local buffer
                    self.transcript_buffer.append(transcript_entry)

                    # Keep buffer manageable (last 100 segments)
                    if len(self.transcript_buffer) > 100:
                        self.transcript_buffer = self.transcript_buffer[-100:]

                    # Schedule sending to Go engine
                    if self.ws:
                        asyncio.run_coroutine_threadsafe(
                            self.send("transcript.segment", transcript_entry),
                            self._loop,
                        )

        logger.info("Audio processing thread stopped")

    def start_audio(self):
        """Start the audio capture and processing pipeline."""
        if self._audio_enabled:
            logger.info("Audio already running")
            return

        self._audio_enabled = True

        # Start capture (try loopback + mic)
        results = self.audio_capture.start(loopback=True, microphone=True)
        logger.info(f"Audio capture started — loopback: {results['loopback']}, mic: {results['microphone']}")

        if not results["loopback"] and not results["microphone"]:
            logger.error("No audio sources available!")
            self._audio_enabled = False
            return

        # Start processing thread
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

    # --- Message handlers ---

    async def handle_ping(self, payload: dict):
        """Respond to ping from Go engine."""
        await self.send("pong", {"status": "ok"})

    async def handle_transcript(self, payload: dict):
        """Process a transcript segment (from external source if any)."""
        speaker = payload.get("speaker", "unknown")
        text = payload.get("text", "")
        logger.info(f"Transcript [{speaker}]: {text}")

    async def handle_screen_frame(self, payload: dict):
        """Process a screen capture frame."""
        logger.info("Received screen frame")
        # TODO: Send to vision model for context extraction

    async def handle_suggestion_request(self, payload: dict):
        """Generate response suggestions based on current context."""
        logger.info("Suggestion requested")
        # TODO: Build prompt with personality + context, call LLM

        await self.send("suggestion.result", {
            "suggestions": [
                {"text": "This is a placeholder suggestion.", "confidence": 0.5},
            ],
        })

    async def handle_profile_switch(self, payload: dict):
        """Switch the active personality profile."""
        profile_name = payload.get("name", "default")
        logger.info(f"Switching profile to: {profile_name}")

    async def handle_briefing_load(self, payload: dict):
        """Load pre-briefing documents/notes."""
        logger.info("Loading briefing content")

    async def handle_mode_change(self, payload: dict):
        """Handle mode toggle from Go engine (audio on/off, vision on/off)."""
        mode = payload.get("mode", "")
        enabled = payload.get("enabled", False)

        logger.info(f"Mode change: {mode} = {enabled}")

        if mode == "audio":
            if enabled:
                self.start_audio()
            else:
                self.stop_audio()
        elif mode == "screen":
            # TODO: Sprint 5
            pass

    async def run(self):
        """Start the AI service."""
        self.running = True
        self._loop = asyncio.get_event_loop()

        logger.info("Phantom AI Service starting...")

        # Load transcription model in background thread to not block startup
        model_thread = threading.Thread(target=self._load_transcription_model, daemon=True)
        model_thread.start()

        # List available audio devices for debugging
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
