"""
Audio Capture Module
Captures system audio (WASAPI loopback) and microphone input on Windows.
Uses pyaudiowpatch for WASAPI loopback (captures speaker output directly).
Uses sounddevice for microphone capture.
"""

import logging
import threading
import queue
import numpy as np

logger = logging.getLogger("phantom-ai")

# Audio config
SAMPLE_RATE = 16000  # Whisper expects 16kHz
CHANNELS = 1
CHUNK_DURATION = 3   # Seconds per chunk
DTYPE = "float32"


class AudioCapture:
    """Captures system audio via WASAPI loopback and/or microphone."""

    def __init__(self, chunk_duration: float = CHUNK_DURATION, sample_rate: int = SAMPLE_RATE):
        self.sample_rate = sample_rate
        self.chunk_duration = chunk_duration
        self.chunk_samples = int(sample_rate * chunk_duration)
        self.audio_queue: queue.Queue = queue.Queue()
        self._running = False

        # Loopback (system audio)
        self._loopback_thread = None
        self._loopback_running = False

        # Mic
        self._mic_stream = None
        self._mic_buffer = np.array([], dtype=np.float32)
        self._mic_lock = threading.Lock()

    def get_devices(self) -> dict:
        """List available audio devices for debugging."""
        result = {
            "all_devices": [],
            "default_input": None,
            "loopback_candidates": [],
        }

        try:
            import sounddevice as sd
            devices = sd.query_devices()
            for i, dev in enumerate(devices):
                dev_info = {
                    "index": i,
                    "name": dev["name"],
                    "max_input_channels": dev["max_input_channels"],
                    "max_output_channels": dev["max_output_channels"],
                    "hostapi": sd.query_hostapis(dev["hostapi"])["name"],
                }
                result["all_devices"].append(dev_info)

            try:
                default = sd.query_devices(kind="input")
                result["default_input"] = {"name": default["name"]}
            except Exception:
                pass
        except Exception as e:
            logger.warning(f"Could not query sounddevice: {e}")

        # Check for WASAPI loopback via pyaudiowpatch
        try:
            import pyaudiowpatch as pyaudio
            p = pyaudio.PyAudio()
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
            result["loopback_candidates"].append({
                "index": default_speakers["index"],
                "name": default_speakers["name"],
                "source": "pyaudiowpatch_wasapi_loopback",
            })
            p.terminate()
        except Exception as e:
            logger.warning(f"pyaudiowpatch loopback detection failed: {e}")

        return result

    def _loopback_capture_loop(self):
        """
        Background thread that captures system audio via WASAPI loopback.
        Uses pyaudiowpatch with blocking reads instead of callbacks.
        """
        try:
            import pyaudiowpatch as pyaudio

            p = pyaudio.PyAudio()

            # Find the default WASAPI speakers, then get its loopback counterpart
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])

            logger.info(f"WASAPI loopback target: {default_speakers['name']}")

            loopback_device = None
            for loopback in p.get_loopback_device_info_generator():
                if loopback["name"].startswith(default_speakers["name"]):
                    loopback_device = loopback
                    break

            if loopback_device is None:
                logger.error("Could not find loopback device for default speakers")
                p.terminate()
                return

            device_rate = int(loopback_device["defaultSampleRate"])
            device_channels = loopback_device["maxInputChannels"]

            logger.info(f"Loopback device: [{loopback_device['index']}] {loopback_device['name']} — {device_rate}Hz, {device_channels}ch")

            # Open loopback stream in blocking mode
            block_size = int(device_rate * 0.5)  # 500ms blocks

            stream = p.open(
                format=pyaudio.paFloat32,
                channels=device_channels,
                rate=device_rate,
                input=True,
                input_device_index=loopback_device["index"],
                frames_per_buffer=block_size,
            )

            logger.info("WASAPI loopback capture started")

            loopback_buffer = np.array([], dtype=np.float32)
            target_samples = int(self.sample_rate * self.chunk_duration)

            while self._loopback_running:
                try:
                    # Blocking read
                    in_data = stream.read(block_size, exception_on_overflow=False)
                    audio = np.frombuffer(in_data, dtype=np.float32)

                    # Convert to mono
                    if device_channels > 1:
                        audio = audio.reshape(-1, device_channels).mean(axis=1)

                    # Resample if needed
                    if device_rate != self.sample_rate:
                        ratio = self.sample_rate / device_rate
                        new_length = int(len(audio) * ratio)
                        if new_length > 0:
                            indices = np.linspace(0, len(audio) - 1, new_length)
                            audio = np.interp(indices, np.arange(len(audio)), audio).astype(np.float32)

                    loopback_buffer = np.concatenate([loopback_buffer, audio])

                    # Emit chunks
                    while len(loopback_buffer) >= target_samples:
                        chunk = loopback_buffer[:target_samples]
                        loopback_buffer = loopback_buffer[target_samples:]
                        self.audio_queue.put(("system", chunk))

                except OSError as e:
                    logger.debug(f"Loopback read error: {e}")
                    continue

            stream.stop_stream()
            stream.close()
            p.terminate()
            logger.info("WASAPI loopback capture stopped")

        except ImportError:
            logger.error("pyaudiowpatch not installed — run: pip install pyaudiowpatch")
        except Exception as e:
            logger.error(f"WASAPI loopback capture error: {e}")
            import traceback
            traceback.print_exc()

    def _mic_callback(self, indata, frames, time_info, status):
        """Callback for microphone audio stream."""
        if status:
            logger.debug(f"Mic status: {status}")

        audio = indata[:, 0] if indata.ndim > 1 else indata.flatten()
        audio = audio.astype(np.float32)

        with self._mic_lock:
            self._mic_buffer = np.concatenate([self._mic_buffer, audio])

            while len(self._mic_buffer) >= self.chunk_samples:
                chunk = self._mic_buffer[:self.chunk_samples]
                self._mic_buffer = self._mic_buffer[self.chunk_samples:]
                self.audio_queue.put(("user", chunk))

    def start_loopback(self) -> bool:
        """Start capturing system audio via WASAPI loopback."""
        try:
            import pyaudiowpatch
        except ImportError:
            logger.error("pyaudiowpatch not installed — run: pip install pyaudiowpatch")
            return False

        self._loopback_running = True
        self._loopback_thread = threading.Thread(target=self._loopback_capture_loop, daemon=True)
        self._loopback_thread.start()
        return True

    def start_microphone(self) -> bool:
        """Start capturing microphone input."""
        try:
            import sounddevice as sd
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
        self._loopback_running = False

        if self._loopback_thread:
            self._loopback_thread.join(timeout=3.0)
            self._loopback_thread = None

        if self._mic_stream:
            self._mic_stream.stop()
            self._mic_stream.close()
            self._mic_stream = None
            logger.info("Microphone capture stopped")

    def get_chunk(self, timeout: float = 1.0):
        """Get the next audio chunk. Returns (source, audio_data) or None."""
        try:
            return self.audio_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    @property
    def is_running(self) -> bool:
        return self._running