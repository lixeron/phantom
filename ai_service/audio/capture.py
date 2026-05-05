"""
Audio Capture Module
Captures system audio (WASAPI loopback) and microphone input on Windows.
Sends audio chunks to the transcription pipeline.
"""

import logging
import threading
import queue
import numpy as np
import sounddevice as sd

logger = logging.getLogger("phantom-ai")

# Audio config
SAMPLE_RATE = 16000  # Whisper expects 16kHz
CHANNELS = 1         # Mono
CHUNK_DURATION = 3   # Seconds per chunk
DTYPE = "float32"


class AudioCapture:
    """Captures system audio via WASAPI loopback and/or microphone."""

    def __init__(self, chunk_duration: float = CHUNK_DURATION, sample_rate: int = SAMPLE_RATE):
        self.sample_rate = sample_rate
        self.chunk_duration = chunk_duration
        self.chunk_samples = int(sample_rate * chunk_duration)
        self.audio_queue: queue.Queue = queue.Queue()
        self._loopback_stream = None
        self._mic_stream = None
        self._running = False
        self._loopback_buffer = np.array([], dtype=np.float32)
        self._mic_buffer = np.array([], dtype=np.float32)
        self._lock = threading.Lock()

    def get_devices(self) -> dict:
        """List available audio devices for debugging."""
        devices = sd.query_devices()
        result = {
            "all_devices": [],
            "default_input": None,
            "loopback_candidates": [],
        }

        for i, dev in enumerate(devices):
            dev_info = {
                "index": i,
                "name": dev["name"],
                "max_input_channels": dev["max_input_channels"],
                "max_output_channels": dev["max_output_channels"],
                "default_samplerate": dev["default_samplerate"],
                "hostapi": sd.query_hostapis(dev["hostapi"])["name"],
            }
            result["all_devices"].append(dev_info)

            # Find WASAPI loopback devices (output devices exposed as input via WASAPI)
            hostapi_name = sd.query_hostapis(dev["hostapi"])["name"]
            if "WASAPI" in hostapi_name and dev["max_input_channels"] > 0:
                if "loopback" in dev["name"].lower() or dev["max_output_channels"] > 0:
                    result["loopback_candidates"].append(dev_info)

        try:
            default = sd.query_devices(kind="input")
            result["default_input"] = {
                "name": default["name"],
                "index": default["index"] if "index" in default else None,
            }
        except Exception:
            pass

        return result

    def _find_loopback_device(self) -> int | None:
        """Find a WASAPI loopback device for capturing system audio."""
        devices = sd.query_devices()
        for i, dev in enumerate(devices):
            hostapi_name = sd.query_hostapis(dev["hostapi"])["name"]
            if "WASAPI" in hostapi_name and dev["max_input_channels"] > 0:
                name_lower = dev["name"].lower()
                if "loopback" in name_lower:
                    logger.info(f"Found loopback device: [{i}] {dev['name']}")
                    return i
        return None

    def _loopback_callback(self, indata, frames, time_info, status):
        """Callback for loopback audio stream."""
        if status:
            logger.debug(f"Loopback status: {status}")

        # Convert to mono if needed and append to buffer
        audio = indata[:, 0] if indata.ndim > 1 else indata.flatten()
        audio = audio.astype(np.float32)

        with self._lock:
            self._loopback_buffer = np.concatenate([self._loopback_buffer, audio])

            # Emit chunks when buffer is full
            while len(self._loopback_buffer) >= self.chunk_samples:
                chunk = self._loopback_buffer[:self.chunk_samples]
                self._loopback_buffer = self._loopback_buffer[self.chunk_samples:]
                self.audio_queue.put(("system", chunk))

    def _mic_callback(self, indata, frames, time_info, status):
        """Callback for microphone audio stream."""
        if status:
            logger.debug(f"Mic status: {status}")

        audio = indata[:, 0] if indata.ndim > 1 else indata.flatten()
        audio = audio.astype(np.float32)

        with self._lock:
            self._mic_buffer = np.concatenate([self._mic_buffer, audio])

            while len(self._mic_buffer) >= self.chunk_samples:
                chunk = self._mic_buffer[:self.chunk_samples]
                self._mic_buffer = self._mic_buffer[self.chunk_samples:]
                self.audio_queue.put(("user", chunk))

    def start_loopback(self) -> bool:
        """Start capturing system audio via WASAPI loopback."""
        device_idx = self._find_loopback_device()
        if device_idx is None:
            logger.warning("No WASAPI loopback device found — system audio capture unavailable")
            logger.info("Tip: Install 'VB-CABLE' or similar virtual audio device for loopback support")
            return False

        try:
            self._loopback_stream = sd.InputStream(
                device=device_idx,
                channels=CHANNELS,
                samplerate=self.sample_rate,
                dtype=DTYPE,
                callback=self._loopback_callback,
                blocksize=int(self.sample_rate * 0.5),  # 500ms blocks
            )
            self._loopback_stream.start()
            self._running = True
            logger.info(f"Loopback capture started (device {device_idx}, {self.sample_rate}Hz)")
            return True
        except Exception as e:
            logger.error(f"Failed to start loopback capture: {e}")
            return False

    def start_microphone(self) -> bool:
        """Start capturing microphone input."""
        try:
            self._mic_stream = sd.InputStream(
                channels=CHANNELS,
                samplerate=self.sample_rate,
                dtype=DTYPE,
                callback=self._mic_callback,
                blocksize=int(self.sample_rate * 0.5),
            )
            self._mic_stream.start()
            logger.info(f"Microphone capture started ({self.sample_rate}Hz)")
            return True
        except Exception as e:
            logger.error(f"Failed to start microphone capture: {e}")
            return False

    def start(self, loopback: bool = True, microphone: bool = True) -> dict:
        """Start audio capture with specified sources."""
        results = {"loopback": False, "microphone": False}

        if loopback:
            results["loopback"] = self.start_loopback()
        if microphone:
            results["microphone"] = self.start_microphone()

        self._running = results["loopback"] or results["microphone"]
        return results

    def stop(self):
        """Stop all audio capture."""
        self._running = False

        if self._loopback_stream:
            self._loopback_stream.stop()
            self._loopback_stream.close()
            self._loopback_stream = None
            logger.info("Loopback capture stopped")

        if self._mic_stream:
            self._mic_stream.stop()
            self._mic_stream.close()
            self._mic_stream = None
            logger.info("Microphone capture stopped")

    def get_chunk(self, timeout: float = 1.0):
        """
        Get the next audio chunk from the queue.
        Returns: (source, audio_data) where source is "system" or "user"
        Returns None if no chunk available within timeout.
        """
        try:
            return self.audio_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    @property
    def is_running(self) -> bool:
        return self._running
