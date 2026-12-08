import asyncio
import math
import queue
import re
import threading
import time
from pathlib import Path
from typing import Any, AsyncIterator, Callable, cast

import numpy as np
import sounddevice as sd  # type: ignore

from rei.core.cancellation import CancelToken
from rei.tts_sidecar.client import TtsSidecarClient, TtsSidecarError
from rei.tts_sidecar.protocol import RECOMMENDED_SPEAKER
from rei.voice.ack_cache import DEFAULT_ACK_PHRASES, AckCache

LevelCallback = Callable[[float], None]

# Envelope / UI update resolution for the speaking animation
FRAME_S = 0.05
# Extra time after the clip's nominal duration before playback is force-stopped
PLAYBACK_TAIL_S = 0.25

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


class TTSError(Exception):
    pass


def split_sentences(text: str) -> list[str]:
    """Split text into spoken sentences for low-TTFA streaming synthesis."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(cleaned) if p.strip()]
    return parts or [cleaned]


def amplitude_envelope(audio: np.ndarray, sample_rate: int, frame_s: float = FRAME_S) -> np.ndarray:
    """Normalised 0..1 RMS envelope, one value per frame_s of audio."""
    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    frame = max(1, int(sample_rate * frame_s))
    n_frames = max(1, math.ceil(len(samples) / frame))
    padded = np.zeros(n_frames * frame, dtype=np.float32)
    padded[: len(samples)] = samples
    rms = np.sqrt(np.mean(padded.reshape(n_frames, frame) ** 2, axis=1))
    peak = float(rms.max()) if rms.size else 0.0
    if peak <= 1e-6:
        return np.zeros(n_frames, dtype=np.float32)
    return cast(np.ndarray, np.clip(rms / peak, 0.0, 1.0).astype(np.float32))


class TextToSpeech:
    """Local Text-to-Speech (VOI-01, VOI-05).

    Supports:
    - Cached acknowledgement phrases played with 0 ms synthesis latency (AckCache).
    - Qwen3-TTS (faster-qwen3-tts CUDA graphs) in an isolated Supervisor sidecar
      with sentence-level PCM streaming.
    - Automatic fallback to Kokoro ONNX, then Windows SAPI5 (pyttsx3).
    """

    def __init__(
        self,
        model_path: Path | None = None,
        voice: str = "af_maple",
        sample_rate: int = 24000,
        *,
        sidecar: TtsSidecarClient | None = None,
        qwen_speaker: str = RECOMMENDED_SPEAKER,
        ack_cache: AckCache | None = None,
        strict_qwen: bool = False,
        chunk_size: int = 4,
    ) -> None:
        self.model_path = model_path
        self.voice = voice
        self.sample_rate = sample_rate
        self.strict_qwen = strict_qwen
        self.sidecar = sidecar
        self.qwen_speaker = qwen_speaker
        self.ack_cache = ack_cache
        self.chunk_size = chunk_size
        self._sidecar_failed = False
        self._active_stream: Any = None
        self._warmed = False

        self.kokoro: Any = None
        if model_path and model_path.exists():
            try:
                from kokoro_onnx import Kokoro

                # Need voices.bin in the same dir as the model or specified
                voices_path = model_path.parent / "voices.bin"
                self.kokoro = Kokoro(str(model_path), str(voices_path))
                print("Loaded Kokoro TTS.")
            except Exception as e:
                print(f"Failed to load Kokoro: {e}")

    @property
    def active_backend(self) -> str:
        if self.sidecar is not None and not self._sidecar_failed:
            return f"qwen3-tts-sidecar ({self.qwen_speaker})"
        if self.kokoro is not None:
            return "kokoro-onnx"
        return "pyttsx3"

    async def warmup(self, *, warm_ack_cache: bool = True) -> dict[str, Any]:
        """Warm up the active TTS engine and optionally pre-synthesise AckCache."""
        t0 = time.perf_counter()
        if self.sidecar is not None and not self._sidecar_failed:
            try:
                await self.sidecar.start()
            except TtsSidecarError as exc:
                if self.strict_qwen:
                    raise
                print(f"Qwen3-TTS sidecar unavailable ({exc}); falling back to Kokoro.")
                self._sidecar_failed = True

        if (self.sidecar is None or self._sidecar_failed) and self.kokoro is not None:
            try:
                await self.synthesize("Ready.")
            except Exception as exc:
                print(f"Kokoro warmup failed: {exc}")

        cached_count = 0
        if warm_ack_cache and self.ack_cache is not None and (
            (self.sidecar is not None and not self._sidecar_failed) or self.kokoro is not None
        ):
            try:
                cached_count = await self.ack_cache.warm(self.synthesize, DEFAULT_ACK_PHRASES)
            except Exception as exc:
                print(f"AckCache warmup failed: {exc}")

        self._warmed = True
        return {
            "backend": self.active_backend,
            "ack_newly_cached": cached_count,
            "warmup_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    async def prepare_output(self) -> None:
        """Prime the selected voice and verify the default output can start."""
        await self.warmup(warm_ack_cache=False)
        greeting = "Systems online. Ready when you are."
        if self.active_backend == "pyttsx3":
            def probe_sapi() -> None:
                import pyttsx3  # type: ignore[import-untyped]
                engine = pyttsx3.init()
                if not engine.getProperty("voices"):
                    raise TTSError("No system voice available")
                volume = engine.getProperty("volume")
                try:
                    engine.setProperty("volume", 0.0)
                    engine.say("Ready.")
                    engine.runAndWait()
                    sd.check_output_settings(channels=1)
                finally:
                    engine.setProperty("volume", volume)
            await asyncio.to_thread(probe_sapi)
            return
        cached = self.ack_cache.lookup(greeting) if self.ack_cache else None
        if cached is None:
            audio, rate = await self.synthesize(greeting)
            if not len(audio):
                raise TTSError("Voice warmup returned no audio")
            if self.ack_cache:
                self.ack_cache.put(greeting, audio, rate)
        else:
            _, rate = cached
        def probe_device() -> None:
            with sd.OutputStream(samplerate=rate, channels=1, dtype="float32") as stream:
                stream.write(np.zeros((128, 1), dtype=np.float32))
        await asyncio.to_thread(probe_device)

    async def speak(
        self,
        text: str,
        cancel_token: CancelToken,
        on_level: LevelCallback = lambda level: None,
    ) -> None:
        cancel_token.raise_if_cancelled()

        if self.ack_cache is not None:
            cached = self.ack_cache.lookup(text)
            if cached is not None:
                audio, sr = cached
                await self.play(audio, sr, cancel_token, on_level)
                return

        if self.sidecar is not None and not self._sidecar_failed:
            sidecar = self.sidecar
            played_any = False
            cacheable = self.ack_cache is not None and (
                text in DEFAULT_ACK_PHRASES or text in {"Hello. What can I do for you?", "You’re welcome."}
                or re.fullmatch(
                    r"Battery is at \d{1,3}%, (?:plugged in|on battery)(?:, battery saver on)?\.", text
                ) is not None
            )
            clip: list[np.ndarray] = []
            clip_rate = self.sample_rate
            try:
                async def _sentence_chunks() -> AsyncIterator[tuple[np.ndarray, int]]:
                    nonlocal played_any, clip_rate
                    for sentence in split_sentences(text):
                        cancel_token.raise_if_cancelled()
                        async for chunk, sr in sidecar.stream_synthesize(
                            sentence,
                            cancel_token,
                            speaker=self.qwen_speaker,
                            chunk_size=self.chunk_size,
                        ):
                            played_any = True
                            if cacheable:
                                clip.append(chunk)
                                clip_rate = sr
                            yield chunk, sr

                await self.play_stream(_sentence_chunks(), cancel_token, on_level)
                if clip and self.ack_cache and not cancel_token.is_cancelled:
                    try:
                        self.ack_cache.put(text, np.concatenate(clip), clip_rate)
                    except OSError:
                        pass  # Audio has already played; caching is optional.
                return
            except asyncio.CancelledError:
                raise
            except TtsSidecarError as exc:
                if self.strict_qwen:
                    raise
                print(f"Qwen3-TTS sidecar error ({exc}); falling back to Kokoro.")
                self._sidecar_failed = True
                if played_any:
                    return

        if self.kokoro:
            sentences = split_sentences(text)
            if len(sentences) <= 1:
                audio, sample_rate = await self.synthesize(text)
                cancel_token.raise_if_cancelled()
                await self.play(audio, sample_rate, cancel_token, on_level)
                return

            # Pipeline synthesis of sentence N+1 while sentence N plays
            next_task: asyncio.Task[tuple[np.ndarray, int]] | None = asyncio.create_task(
                self.synthesize(sentences[0])
            )
            try:
                for idx in range(len(sentences)):
                    cancel_token.raise_if_cancelled()
                    if next_task is None:
                        break
                    audio, sample_rate = await next_task
                    if idx + 1 < len(sentences):
                        next_task = asyncio.create_task(self.synthesize(sentences[idx + 1]))
                    else:
                        next_task = None
                    cancel_token.raise_if_cancelled()
                    await self.play(audio, sample_rate, cancel_token, on_level)
            finally:
                if next_task is not None and not next_task.done():
                    next_task.cancel()
                    await asyncio.gather(next_task, return_exceptions=True)
        else:
            await self._speak_sapi(text, cancel_token, on_level)

    async def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        if self.sidecar is not None and not self._sidecar_failed:
            try:
                return await self.sidecar.synthesize(text, speaker=self.qwen_speaker)
            except TtsSidecarError as exc:
                if self.strict_qwen:
                    raise
                print(f"Qwen3-TTS synthesize failed ({exc}); falling back to Kokoro.")
                self._sidecar_failed = True

        if not self.kokoro:
            raise TTSError("Kokoro is not loaded")
        kokoro = self.kokoro

        def _synth() -> tuple[np.ndarray, int]:
            samples, sample_rate = kokoro.create(text, voice=self.voice, speed=1.0, lang="en-us")
            return cast(np.ndarray, samples), int(sample_rate)

        try:
            return await asyncio.get_running_loop().run_in_executor(None, _synth)
        except Exception as e:
            raise TTSError(f"Kokoro synthesis failed: {e}")

    async def play_stream(
        self,
        chunks: AsyncIterator[tuple[np.ndarray, int]],
        cancel_token: CancelToken,
        on_level: LevelCallback = lambda level: None,
    ) -> None:
        """Stream incoming PCM chunks immediately while driving FRAME_S RMS updates."""
        output_stream_cls = getattr(sd, "OutputStream", None)
        if output_stream_cls is None:
            # Test double fallback (e.g. FakeSD with only play/stop)
            async for chunk, sr in chunks:
                cancel_token.raise_if_cancelled()
                await self.play(chunk, sr, cancel_token, on_level)
            return

        pcm_queue: queue.Queue[np.ndarray] = queue.Queue()
        finished_event = threading.Event()
        level_lock = threading.Lock()
        pending = np.zeros(0, dtype=np.float32)
        running_peak = 0.15
        current_level = 0.0
        stream: Any = None

        def _callback(outdata: np.ndarray, frames: int, _time_info: Any, _status: Any) -> None:
            nonlocal pending, running_peak, current_level
            buf = pending
            while len(buf) < frames:
                try:
                    buf = np.concatenate([buf, pcm_queue.get_nowait()])
                except queue.Empty:
                    break
            n = min(frames, len(buf))
            if n > 0:
                outdata[:n, 0] = buf[:n]
                rms = float(np.sqrt(np.mean(buf[:n] ** 2)))
                running_peak = max(0.15, running_peak * 0.995, rms)
                lvl = min(1.0, max(0.0, rms / running_peak))
            else:
                lvl = 0.0
            if n < frames:
                outdata[n:, 0] = 0.0
            pending = buf[n:]
            with level_lock:
                current_level = lvl
            if n == 0 and finished_event.is_set() and pcm_queue.empty():
                raise sd.CallbackStop()

        async def _pump() -> None:
            nonlocal stream
            waiting_for_voice = True
            try:
                async for chunk, sr in chunks:
                    if cancel_token.is_cancelled:
                        break
                    samples = np.asarray(chunk, dtype=np.float32).reshape(-1)
                    if not samples.size:
                        continue
                    if waiting_for_voice:
                        onset = np.flatnonzero(np.abs(samples) > 0.0005)
                        if not onset.size:
                            continue
                        # Preserve the attack while discarding synthesized lead-in silence.
                        samples = samples[max(0, int(onset[0]) - int(sr * .015)):]
                        waiting_for_voice = False
                    if stream is None:
                        blocksize = max(1, int(sr * FRAME_S))
                        stream = output_stream_cls(
                            samplerate=sr,
                            channels=1,
                            dtype="float32",
                            blocksize=blocksize,
                            latency="low",
                            callback=_callback,
                        )
                        self._active_stream = stream
                        pcm_queue.put_nowait(samples)
                        stream.start()
                    else:
                        pcm_queue.put_nowait(samples)
            finally:
                finished_event.set()

        pump_task = asyncio.create_task(_pump())
        try:
            while not cancel_token.is_cancelled:
                if pump_task.done():
                    # Propagate producer errors (e.g. TtsSidecarError) if not yet raised
                    exc = pump_task.exception()
                    if exc is not None:
                        raise exc
                    if stream is None or not stream.active:
                        break
                with level_lock:
                    lvl = current_level
                on_level(lvl)
                await asyncio.sleep(FRAME_S)
        finally:
            if not pump_task.done():
                pump_task.cancel()
                await asyncio.gather(pump_task, return_exceptions=True)
            self.stop_immediately()
            on_level(0.0)

    async def play(
        self,
        audio: np.ndarray,
        sample_rate: int,
        cancel_token: CancelToken,
        on_level: LevelCallback = lambda level: None,
    ) -> None:
        """Play cached PCM through the same callback and cancellation path as streamed speech."""
        if getattr(sd, "OutputStream", None) is not None:
            async def clip() -> AsyncIterator[tuple[np.ndarray, int]]:
                yield audio, sample_rate
            await self.play_stream(clip(), cancel_token, on_level)
            return
        envelope = amplitude_envelope(audio, sample_rate)
        duration = len(np.asarray(audio).reshape(-1)) / float(sample_rate)
        loop = asyncio.get_running_loop()

        try:
            sd.play(audio, sample_rate)
        except Exception as e:
            raise TTSError(f"Audio output failed: {e}")

        start = loop.time()
        try:
            while not cancel_token.is_cancelled:
                elapsed = loop.time() - start
                if elapsed >= duration + PLAYBACK_TAIL_S:
                    break
                idx = int(elapsed / FRAME_S)
                on_level(float(envelope[idx]) if idx < len(envelope) else 0.0)
                await asyncio.sleep(FRAME_S)
        finally:
            self.stop_immediately()
            on_level(0.0)

    async def _speak_sapi(self, text: str, cancel_token: CancelToken, on_level: LevelCallback) -> None:
        """Fallback to pyttsx3 (SAPI5).

        init/say/runAndWait all run in the same worker thread: SAPI's COM
        objects are apartment-bound and silently fail if used across threads.
        """
        stopped = threading.Event()
        loop = asyncio.get_running_loop()

        def _speak_sync() -> None:
            import pyttsx3  # type: ignore[import-untyped]

            engine = pyttsx3.init()
            engine.connect("started-word", lambda *args, **kwargs: loop.call_soon_threadsafe(on_level, 0.5))
            engine.say(text)
            engine.startLoop(False)
            try:
                while not stopped.is_set():
                    engine.iterate()
                    if not engine.isBusy():
                        break
                    stopped.wait(.015)
                if stopped.is_set():
                    engine.stop()
                    engine.iterate()
            finally:
                engine.endLoop()

        task = asyncio.create_task(asyncio.to_thread(_speak_sync))
        cancel = asyncio.create_task(cancel_token.wait())
        try:
            await asyncio.wait({task, cancel}, timeout=len(text) * .12 + 6, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stopped.set()
            cancel.cancel()
            await asyncio.gather(cancel, return_exceptions=True)
            await task
            on_level(0.0)

    def stop_immediately(self) -> None:
        """Hard stop for barge-in (VOI-05)."""
        if self._active_stream is not None:
            try:
                abort = getattr(self._active_stream, "abort", self._active_stream.stop)
                abort()
                self._active_stream.close()
            except Exception as e:
                print(f"OutputStream stop failed: {e}")
            self._active_stream = None
        try:
            sd.stop()
        except Exception as e:
            print(f"Audio stop failed: {e}")

    async def close(self) -> None:
        self.stop_immediately()
        if self.sidecar is not None:
            await self.sidecar.shutdown()
