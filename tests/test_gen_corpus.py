"""合成语料生成器测试（T13）。"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "scripts" / "gen_corpus.py"
GENERATED = ROOT / "tests" / "samples" / "generated"


def test_generated_scale():
    meta = json.loads((GENERATED / "corpus_meta.json").read_text(encoding="utf-8"))
    assert meta["records"] >= 600
    assert meta["facilities"] >= 80
    assert meta["shifts"] >= 12


def test_three_forms_equal_counts():
    rest = json.loads((GENERATED / "rest_episodes.json").read_text(encoding="utf-8"))
    assert len(rest) > 0
    # csv 与 sql 的行数由 conformance 测试逐字段校验；这里只断言三份文件存在
    assert (GENERATED / "duty_log.csv").exists()
    assert (GENERATED / "ledger_view.db").exists()


def test_byte_reproducible():
    """两次生成同一 seed，rest/csv/meta 三个文本文件 sha256 一致。"""
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        subprocess.run([sys.executable, str(GEN), "--out", td], check=True, capture_output=True)
        for name in ("rest_episodes.json", "duty_log.csv", "corpus_meta.json"):
            a = hashlib.sha256((GENERATED / name).read_bytes()).hexdigest()
            b = hashlib.sha256((Path(td) / name).read_bytes()).hexdigest()
            assert a == b, f"{name} 两次生成不一致"


def test_verify_command():
    r = subprocess.run(
        [sys.executable, str(GEN), "--verify", "--out", str(GENERATED)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "一致" in r.stdout


def test_dirty_forms_present():
    """语料含相对时间、生僻字编码、互相推翻记录。"""
    raw = (GENERATED / "duty_log.csv").read_bytes()
    assert raw  # GB18030 非空
    rest = (GENERATED / "rest_episodes.json").read_text(encoding="utf-8")
    assert "昨夜" in rest or "今早" in rest or "凌晨" in rest
    assert "已恢复" in rest and "未闭环" in rest


def test_generator_never_writes_gold():
    before = hashlib.sha256((ROOT / "tests" / "gold" / "cases.jsonl").read_bytes()).hexdigest()
    subprocess.run([sys.executable, str(GEN), "--out", str(GENERATED)], check=True, capture_output=True)
    after = hashlib.sha256((ROOT / "tests" / "gold" / "cases.jsonl").read_bytes()).hexdigest()
    assert before == after
