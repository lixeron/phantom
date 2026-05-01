"""
Phantom AI Service
Connects to the Go engine via WebSocket and handles:
- Personality profile management
- LLM orchestration (prompt building + API calls)
- Context/memory management
"""

import asyncio
import json
import logging
import signal
import sys

import websockets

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
        }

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

    # --- Message handlers ---

    async def handle_ping(self, payload: dict):
        """Respond to ping from Go engine."""
        await self.send("pong", {"status": "ok"})
        logger.debug("Ping/pong")

    async def handle_transcript(self, payload: dict):
        """Process a transcript segment from the audio pipeline."""
        speaker = payload.get("speaker", "unknown")
        text = payload.get("text", "")
        logger.info(f"Transcript [{speaker}]: {text}")
        # TODO: Add to conversation context, trigger suggestion if needed

    async def handle_screen_frame(self, payload: dict):
        """Process a screen capture frame."""
        logger.info("Received screen frame")
        # TODO: Send to vision model for context extraction

    async def handle_suggestion_request(self, payload: dict):
        """Generate response suggestions based on current context."""
        logger.info("Suggestion requested")
        # TODO: Build prompt with personality + context, call LLM

        # Placeholder response
        await self.send("suggestion.result", {
            "suggestions": [
                {"text": "This is a placeholder suggestion.", "confidence": 0.5},
            ],
        })

    async def handle_profile_switch(self, payload: dict):
        """Switch the active personality profile."""
        profile_name = payload.get("name", "default")
        logger.info(f"Switching profile to: {profile_name}")
        # TODO: Load profile from database

    async def handle_briefing_load(self, payload: dict):
        """Load pre-briefing documents/notes."""
        logger.info("Loading briefing content")
        # TODO: Chunk and embed briefing content

    async def run(self):
        """Start the AI service."""
        self.running = True
        logger.info("Phantom AI Service starting...")
        await self.connect()

    def stop(self):
        """Stop the AI service."""
        self.running = False
        logger.info("Phantom AI Service stopping...")


def main():
    service = PhantomAIService()

    # Handle Ctrl+C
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
