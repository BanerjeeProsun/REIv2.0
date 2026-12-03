"""Latency benchmark skeleton logging per-stage timestamps for Rei voice/turn pipeline."""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Sequence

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


async def run_benchmark(iterations: int, stage_delay_ms: float, out_path: Path | None) -> int:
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark per-stage latency for Rei turns")
    parser.add_argument("--iterations", type=int, default=3, help="Number of simulated turns to run")
    parser.add_argument("--stage-delay-ms", type=float, default=2.0, help="Simulated per-stage delay (ms)")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSONL output file path")
    args = parser.parse_args(list(argv) if argv is not None else None)
    _ = asdict  # exported dataclass compatibility
    return asyncio.run(run_benchmark(args.iterations, args.stage_delay_ms, args.out))


if __name__ == "__main__":
    raise SystemExit(main())
