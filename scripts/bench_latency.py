"""Latency benchmark for Rei voice/turn pipeline (simulated and real hardware modes)."""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import statistics
import subprocess  # noqa: S404
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence

STAGES: tuple[str, ...] = (
    "end_of_speech",
    "stt_done",
    "plan_done",
    "action_done",
    "first_audio_out",
)


@dataclass
class LatencyTrace:
    """Monotonic (ns) and computed stage durations (ms) for one turn."""

    turn_id: str
    timestamps_ns: dict[str, int] = field(default_factory=dict)

    def mark(self, stage: str, *, ts_ns: int | None = None) -> int:
        if stage not in STAGES:
            raise ValueError(f"Unknown latency stage {stage!r}; expected one of {STAGES}")
        value = ts_ns if ts_ns is not None else time.perf_counter_ns()
        self.timestamps_ns[stage] = value
        return value

    def stage_deltas_ms(self) -> dict[str, float]:
        """Compute elapsed milliseconds between consecutive recorded stages."""
        deltas: dict[str, float] = {}
        ordered = [(s, self.timestamps_ns[s]) for s in STAGES if s in self.timestamps_ns]
        for (prev_stage, prev_ns), (curr_stage, curr_ns) in zip(ordered, ordered[1:]):
            deltas[f"{prev_stage}_to_{curr_stage}_ms"] = round((curr_ns - prev_ns) / 1_000_000.0, 3)
        if "end_of_speech" in self.timestamps_ns and "first_audio_out" in self.timestamps_ns:
            total = (self.timestamps_ns["first_audio_out"] - self.timestamps_ns["end_of_speech"]) / 1_000_000.0
            deltas["e2e_ms"] = round(total, 3)
        return deltas

    def to_record(self) -> dict[str, object]:
        return {
            "turn_id": self.turn_id,
            "recorded_at": time.time(),
            "timestamps_ns": dict(self.timestamps_ns),
            "deltas_ms": self.stage_deltas_ms(),
        }


class LatencyRecorder:
    """Collects LatencyTrace records across runs and formats JSONL / summary output."""

    def __init__(self) -> None:
        self.traces: list[LatencyTrace] = []

    def start_trace(self, turn_id: str) -> LatencyTrace:
        trace = LatencyTrace(turn_id=turn_id)
        self.traces.append(trace)
        return trace

    def summarize(self) -> dict[str, dict[str, float]]:
        by_metric: dict[str, list[float]] = {}
        for trace in self.traces:
            for metric, val in trace.stage_deltas_ms().items():
                by_metric.setdefault(metric, []).append(val)

        summary: dict[str, dict[str, float]] = {}
        for metric, values in by_metric.items():
            ordered = sorted(values)
            p95_idx = min(len(ordered) - 1, max(0, int(round(0.95 * (len(ordered) - 1)))))
            summary[metric] = {
                "count": float(len(ordered)),
                "mean_ms": round(statistics.fmean(ordered), 3),
                "p50_ms": round(statistics.median(ordered), 3),
                "p95_ms": round(ordered[p95_idx], 3),
            }
        return summary


async def _simulate_turn(recorder: LatencyRecorder, index: int, stage_delay_ms: float) -> LatencyTrace:
    trace = recorder.start_trace(f"sim-{index:04d}")
    delay_s = max(0.0, stage_delay_ms / 1000.0)
    trace.mark("end_of_speech")
    for stage in STAGES[1:]:
        if delay_s > 0:
            await asyncio.sleep(delay_s)
        trace.mark(stage)
    return trace


async def _run_simulated(iterations: int, stage_delay_ms: float, out_path: Path | None) -> int:
    recorder = LatencyRecorder()
    for i in range(iterations):
        trace = await _simulate_turn(recorder, i, stage_delay_ms)
        line = json.dumps(trace.to_record())
        print(line)
        if out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with out_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")

    summary = recorder.summarize()
    print(json.dumps({"summary": summary, "stages": list(STAGES)}), file=sys.stderr)
    return 0


def query_gpu_vram_mb() -> tuple[float, float]:
    """Return (used_mb, total_mb) from nvidia-smi, or (0.0, 0.0) if unavailable."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return 0.0, 0.0
    try:
        out = subprocess.check_output(  # noqa: S603
            [exe, "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            text=True,
            timeout=3.0,
        ).strip()
        first = out.splitlines()[0]
        used_s, total_s = [p.strip() for p in first.split(",")]
        return float(used_s), float(total_s)
    except Exception:
        return 0.0, 0.0


async def _run_real_benchmark(
    iterations: int,
    models_dir: Path,
    lockfile_path: Path,
    use_sidecar: bool,
    out_path: Path | None,
) -> int:
    import tempfile

    import numpy as np

    from rei.capabilities.builtin import register_builtin
    from rei.capabilities.registry import CapabilityRegistry
    from rei.core.cancellation import CancelToken
    from rei.core.prompt_builder import PromptBuilder
    from rei.models.fast_path import propose_fast_path_json
    from rei.models.loader import ModelLoader
    from rei.models.local_planner import LocalPlanner
    from rei.tts_sidecar.client import TtsSidecarClient
    from rei.voice.ack_cache import AckCache
    from rei.voice.loop import END_SILENCE_S
    from rei.voice.stt import SpeechToText
    from rei.voice.tts import TextToSpeech, split_sentences

    loader = ModelLoader(lockfile_path)
    kokoro_path = loader.verify_and_get_path(models_dir, "kokoro-v0_19.onnx")
    llm_path = loader.verify_and_get_path(models_dir, "Llama-3.2-1B-Instruct-Q4_K_M.gguf")

    with tempfile.TemporaryDirectory(prefix="rei_bench_ack_") as tmp_dir:
        ack_cache = AckCache(cache_dir=Path(tmp_dir))
        sidecar = (
            TtsSidecarClient(models_dir=models_dir, lockfile_path=lockfile_path)
            if use_sidecar
            else None
        )
        tts = TextToSpeech(kokoro_path, sidecar=sidecar, ack_cache=ack_cache)

        t0 = time.perf_counter()
        tts_warmup_info = await tts.warmup(warm_ack_cache=True)
        tts_warmup_ms = (time.perf_counter() - t0) * 1000.0

        # Synthesise a reference voice prompt to benchmark STT
        ref_audio, ref_sr = await tts.synthesize("Open notepad and set volume to fifty percent.")
        n16 = max(1, int(len(ref_audio) * 16000 / ref_sr))
        audio_16k = np.interp(
            np.linspace(0, len(ref_audio) - 1, n16),
            np.arange(len(ref_audio)),
            ref_audio,
        ).astype(np.float32)

        t0 = time.perf_counter()
        stt = SpeechToText()
        stt_init_ms = (time.perf_counter() - t0) * 1000.0

        reg = CapabilityRegistry()
        register_builtin(reg)
        specs = reg.get_all_specs()
        pb = PromptBuilder()
        sys_prefix = pb.build_system_prefix(specs)
        schema = pb.planner_schema(specs)

        t0 = time.perf_counter()
        planner = LocalPlanner(llm_path, n_ctx=4096, n_gpu_layers=-1)
        llm_load_ms = (time.perf_counter() - t0) * 1000.0
        llm_warmup_ms = planner.warmup(system=sys_prefix, schema=schema)

        recorder = LatencyRecorder()
        fast_path_prompts = ["open notepad", "set volume to 50", "pause the music"]
        llm_prompts = ["what is the capital of Japan", "tell me a fun fact about space", "who are you"]

        details: list[dict[str, Any]] = []
        for idx in range(iterations):
            # 1. Fast-path turn (cached ack)
            trace_fp = recorder.start_trace(f"fast-{idx:04d}")
            base_ns = time.perf_counter_ns()
            trace_fp.mark("end_of_speech", ts_ns=base_ns)
            await stt.transcribe(audio_16k, CancelToken())
            trace_fp.mark("stt_done")
            cmd = fast_path_prompts[idx % len(fast_path_prompts)]
            _ = propose_fast_path_json(cmd, reg)
            trace_fp.mark("plan_done")
            trace_fp.mark("action_done")
            _ = ack_cache.lookup("Done.")
            trace_fp.mark("first_audio_out")

            # 2. LLM + TTS streaming TTFA turn
            trace_llm = recorder.start_trace(f"llm-{idx:04d}")
            trace_llm.mark("end_of_speech")
            await stt.transcribe(audio_16k, CancelToken())
            trace_llm.mark("stt_done")
            u = llm_prompts[idx % len(llm_prompts)]
            _ = await planner.generate_json(
                sys_prefix, pb.build_user_prompt(u), schema, CancelToken(), max_tokens=128
            )
            trace_llm.mark("plan_done")
            trace_llm.mark("action_done")
            reply = "Got it. Here is a quick summary of what you asked for."
            first_chunk_seen = False
            if tts.sidecar is not None and not tts._sidecar_failed:
                first_sentence = split_sentences(reply)[0]
                async for _chunk, _sr in tts.sidecar.stream_synthesize(
                    first_sentence, CancelToken(), speaker=tts.qwen_speaker, chunk_size=tts.chunk_size
                ):
                    if not first_chunk_seen:
                        trace_llm.mark("first_audio_out")
                        first_chunk_seen = True
            if not first_chunk_seen:
                await tts.synthesize(split_sentences(reply)[0])
                trace_llm.mark("first_audio_out")

            details.append({"fast": trace_fp.to_record(), "llm": trace_llm.to_record()})

        sidecar_vram_mb = 0.0
        if tts.sidecar is not None and tts.sidecar.is_ready:
            try:
                pong = await tts.sidecar.ping()
                sidecar_vram_mb = float(pong.get("vram_mb", 0.0))
            except Exception as exc:
                print(f"Sidecar ping failed during benchmark: {exc}", file=sys.stderr)
        gpu_vram_used_mb, gpu_vram_total_mb = query_gpu_vram_mb()
        await tts.close()

    summary = recorder.summarize()
    report = {
        "mode": "real",
        "vad_end_silence_ms": round(END_SILENCE_S * 1000.0, 1),
        "tts_backend": tts.active_backend,
        "tts_warmup": tts_warmup_info,
        "tts_warmup_total_ms": round(tts_warmup_ms, 2),
        "stt_init_ms": round(stt_init_ms, 2),
        "stt_device": stt.device,
        "llm_load_ms": round(llm_load_ms, 2),
        "llm_warmup_ms": round(llm_warmup_ms, 2),
        "sidecar_vram_mb": sidecar_vram_mb,
        "gpu_vram_used_mb": gpu_vram_used_mb,
        "gpu_vram_total_mb": gpu_vram_total_mb,
        "summary": summary,
        "stages": list(STAGES),
        "turns": details,
    }
    line = json.dumps(report)
    print(line)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    print(json.dumps({"summary": summary, "stages": list(STAGES)}), file=sys.stderr)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark per-stage latency for Rei turns")
    parser.add_argument("--iterations", type=int, default=3, help="Number of turns to run")
    parser.add_argument("--stage-delay-ms", type=float, default=2.0, help="Simulated per-stage delay (ms)")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSONL output file path")
    parser.add_argument("--real", action="store_true", help="Run real STT + Planner + TTS pipeline benchmark")
    parser.add_argument("--models-dir", type=Path, default=Path("models"), help="Models directory for --real")
    parser.add_argument("--lockfile", type=Path, default=Path("models.lock"), help="models.lock path for --real")
    parser.add_argument("--no-sidecar", action="store_true", help="Disable Qwen3-TTS sidecar in --real mode")
    args = parser.parse_args(list(argv) if argv is not None else None)
    _ = asdict  # exported dataclass compatibility
    if args.real:
        return asyncio.run(
            _run_real_benchmark(args.iterations, args.models_dir, args.lockfile, not args.no_sidecar, args.out)
        )
    return asyncio.run(_run_simulated(args.iterations, args.stage_delay_ms, args.out))


if __name__ == "__main__":
    raise SystemExit(main())
