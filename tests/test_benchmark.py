"""T50：benchmark 三项指标落在门槛内，报告文件生成。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def metrics() -> dict:
    import sys
    sys.path.insert(0, str(PROJECT_ROOT / "tools"))
    import bench_product
    return bench_product.run()


def test_three_metrics_within_thresholds(metrics: dict) -> None:
    """耗时 / 一致性 / 可回指率三项都在 spec 门槛内。"""
    t = metrics["thresholds"]
    assert metrics["product_sec"] <= t["product_sec_max"]
    assert metrics["set_agreement"] >= t["set_agreement_min"]
    assert metrics["traceable_rate"] >= t["traceable_min"]
    assert metrics["pass"] is True


def test_scale_validation(metrics: dict) -> None:
    """规模验证：一班 ≥50 条、事实账累积 ≥1000 行。"""
    assert metrics["facts_scanned"] >= 50
    assert metrics["scale_facts"] >= 1000
    assert metrics["scale_ok"] is True
    assert metrics["scale_sec"] < 5.0


def test_speedup_is_credible(metrics: dict) -> None:
    """加速比用含人在环的 40 秒口径，不拿毫秒计算时间夸大。"""
    assert 10 <= metrics["speedup"] <= 30
    assert metrics["machine_sec"] < 1.0


def test_report_files_generated(tmp_path: Path) -> None:
    """报告文件真实生成（JSON + Markdown）。"""
    import sys
    sys.path.insert(0, str(PROJECT_ROOT / "tools"))
    import bench_product
    out = tmp_path / "reports"
    assert bench_product.main(["--out", str(out)]) == 0
    assert (out / "benchmark.json").exists()
    assert (out / "benchmark.md").exists()
    data = json.loads((out / "benchmark.json").read_text(encoding="utf-8"))
    assert data["pass"] is True
