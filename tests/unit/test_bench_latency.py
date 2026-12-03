import importlib.util
import json
import sys
from pathlib import Path
from typing import Any


def _load_bench_module() -> Any:
    path = Path(__file__).resolve().parents[2] / "scripts" / "bench_latency.py"
    spec = importlib.util.spec_from_file_location("bench_latency", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_bench_latency_simulated_mode(tmp_path: Path) -> None:
    bench = _load_bench_module()
    out_file = tmp_path / "bench.jsonl"
    rc = bench.main(["--iterations", "2", "--stage-delay-ms", "1", "--out", str(out_file)])
    assert rc == 0
    lines = out_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    rec = json.loads(lines[0])
    assert rec["turn_id"] == "sim-0000"
    assert "e2e_ms" in rec["deltas_ms"]


def test_latency_recorder_summary() -> None:
    bench = _load_bench_module()
    rec = bench.LatencyRecorder()
    t = rec.start_trace("t1")
    t.mark("end_of_speech", ts_ns=1_000_000)
    t.mark("stt_done", ts_ns=2_000_000)
    t.mark("first_audio_out", ts_ns=5_000_000)
    summary = rec.summarize()
    assert summary["e2e_ms"]["mean_ms"] == 4.0
