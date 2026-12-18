"""混合召回基准测试（T29）：报告生成 + 融合命中率 ≥ 最优单路。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "tools" / "bench_retrieval.py"


def test_benchmark_report_generated():
    result = subprocess.run([sys.executable, str(BENCH)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    report = ROOT / "reports" / "retrieval-benchmark.md"
    assert report.exists()
    text = report.read_text(encoding="utf-8")
    assert "命中率" in text and "单路" in text and "融合" in text and "漏项" in text


def test_fusion_beats_best_single():
    data = json.loads((ROOT / "reports" / "retrieval-benchmark.json").read_text(encoding="utf-8"))
    assert data["questions"] >= 30
    assert data["fusion_beats_single"], data
    assert data["fused"] >= data["best_single"]
    assert data["fused_two_path"] > 0  # 向量不可用降级仍可用


def test_two_path_degraded_still_works():
    data = json.loads((ROOT / "reports" / "retrieval-benchmark.json").read_text(encoding="utf-8"))
    assert data["metrics"]["fused_two"]["tp"] > 0
