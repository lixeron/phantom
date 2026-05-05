"""
Transcription Module
Real-time speech-to-text using Faster-Whisper.
Supports both GPU (CUDA) and CPU inference.
"""

import logging
import time
import numpy as np

logger = logging.getLogger("phantom-ai")


class Transcriber:
    """Real-time audio transcription using Faster-Whisper."""

    def __init__(self, model_size: str = "base", device: str = "auto"):
        """
        Initialize the transcriber.

        Args:
            model_size: Whisper model size — "tiny", "base", "small", "medium"
                        Smaller = faster but less accurate.
                        "base" is a good default for real-time on RTX 3050.
            device: "cuda" for GPU, "cpu" for CPU, "auto" to detect.
        """
        self.model_size = model_size
        self.device = device
        self.model = None
        self._loaded = False

    def load(self) -> bool:
        """Load the Whisper model. Call this once at startup."""
        try:
            from faster_whisper import WhisperModel

            # Determine compute device
            if self.device == "auto":
                try:
                    import torch
                    compute_device = "cuda" if torch.cuda.is_available() else "cpu"
                except ImportError:
                    compute_device = "cpu"
            else:
                compute_device = self.device

            compute_type = "float16" if compute_device == "cuda" else "int8"

            logger.info(
                f"Loading Whisper model '{self.model_size}' on {compute_device} ({compute_type})..."
            )

            start = time.time()
            self.model = WhisperModel(
                self.model_size,
                device=compute_device,
                compute_type=compute_type,
            )
            elapsed = time.time() - start

            self._loaded = True
            logger.info(f"Whisper model loaded in {elapsed:.1f}s ({compute_device})")
            return True

        except ImportError as e:
            logger.error(f"faster-whisper not installed: {e}")
            logger.info("Install with: pip install faster-whisper")
            return False
        except Exception as e:
            logger.error(f"Failed to load Whisper model: {e}")
            return False

    def transcribe(self, audio: np.ndarray, language: str = "en") -> list[dict]:
        """
        Transcribe an audio chunk.

        Args:
            audio: numpy float32 array of audio samples (16kHz mono)
            language: language code (default "en")

        Returns:
            List of segments: [{"text": "...", "start": 0.0, "end": 3.0, "confidence": 0.95}]
        """
        if not self._loaded or self.model is None:
            logger.warning("Transcriber not loaded — skipping")
            return []

        # Skip silent/near-silent chunks
        if np.abs(audio).max() < 0.01:
            return []

        try:
            start = time.time()

            segments, info = self.model.transcribe(
                audio,
                language=language,
                beam_size=1,           # Fastest beam search
                best_of=1,             # No sampling alternatives
                vad_filter=True,       # Skip silence
                vad_parameters=dict(
                    min_silence_duration_ms=500,
                    speech_pad_ms=200,
                ),
                without_timestamps=False,
            )

            results = []
            for seg in segments:
                text = seg.text.strip()
                if text:
                    results.append({
                        "text": text,
                        "start": round(seg.start, 2),
                        "end": round(seg.end, 2),
                        "confidence": round(seg.avg_log_prob, 3) if hasattr(seg, "avg_log_prob") else 0.0,
                    })

            elapsed = time.time() - start

            if results:
                combined = " ".join(r["text"] for r in results)
                logger.debug(f"Transcribed ({elapsed:.2f}s): {combined}")

            return results

        except Exception as e:
            logger.error(f"Transcription error: {e}")
            return []

    @property
    def is_loaded(self) -> bool:
        return self._loaded
