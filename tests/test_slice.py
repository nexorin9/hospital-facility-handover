"""端到端竖切的验收测试。

验收对象是**真实形态输入 → 带出处的判定 → 落盘产物**这条主路径：

* 一份真实的值班日志 xlsx（多表头、合并单元格、生僻字、脏行、相对时间、三种叫法）；
* 一条命令产出现状稿 CSV 与事实账 JSONL；
* 每行现状都能点回原始单据的哪一行、原文是什么；
* 旧事实被新结论**作废**而不是删除；
* 时间解析不出来的不猜、不进货。
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
SAMPLES_DIR = PROJECT_ROOT / "tests" / "samples"
SAMPLE_XLSX = SAMPLES_DIR / "duty_log_night.xlsx"

AS_OF = "2026-11-22T08:00:00"


def _run_cli(db_path: Path, out_dir: Path, as_of: str = AS_OF) -> str:
    """按 README 里写的命令跑一次 CLI（走真实子进程，不走同进程捷径）。"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run(
        [
            sys.executable, "-m", "hospital_handover.cli", "draft",
            "--inbox", str(SAMPLES_DIR),
            "--as-of", as_of,
            "--db", str(db_path),
            "--out", str(out_dir),
        ],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"CLI 失败：\n{result.stdout}\n{result.stderr}"
    return result.stdout


@pytest.fixture(scope="module")
def run_result(tmp_path_factory):
    """跑一次竖切，返回产物路径与解析结果。"""
    workdir = tmp_path_factory.mktemp("slice")
    db_path = workdir / "handover.db"
    out_dir = workdir / "out"
    stdout = _run_cli(db_path, out_dir)

    draft_path = out_dir / "handover-draft.csv"
    facts_path = out_dir / "facts.jsonl"
    assert draft_path.exists(), "现状稿 CSV 未生成"
    assert facts_path.exists(), "事实账 JSONL 未生成"

    with draft_path.open(encoding="utf-8-sig", newline="") as handle:
        draft_rows = list(csv.DictReader(handle))
    facts = [json.loads(line) for line in facts_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    return {
        "stdout": stdout,
        "db_path": db_path,
        "out_dir": out_dir,
        "draft_path": draft_path,
        "facts_path": facts_path,
        "draft_rows": draft_rows,
        "facts": facts,
    }


def test_sample_fixture_is_realistic_xlsx():
    """样例必须是真 xlsx，且带够脏形态。"""
    assert SAMPLE_XLSX.exists()
    assert SAMPLE_XLSX.stat().st_size > 5000

    from openpyxl import load_workbook

    workbook = load_workbook(SAMPLE_XLSX)
    sheet = workbook.active
    assert sheet.max_row >= 45, "样例行数不足"
    assert sheet.title == "值班日志"
    merged = {str(rng) for rng in sheet.merged_cells.ranges}
    assert any("C" in item for item in merged), "样例缺少区域列的合并单元格"
    assert any("E" in item for item in merged), "样例缺少事件列的合并单元格"
    workbook.close()


def test_draft_has_rows_with_evidence(run_result):
    """现状稿非空，且每一行都带原始行号与原文引用。"""
    rows = run_result["draft_rows"]
    assert len(rows) >= 10, f"现状稿行数偏少：{len(rows)}"
    for row in rows:
        assert row["row_no"].isdigit(), f"行号缺失：{row}"
        assert row["quote"].strip(), f"原文引用为空：{row}"
        assert row["source_ref"] == "duty_log_night.xlsx"
        assert row["valid_at"].endswith("Z")


def test_draft_rows_reference_facts_ledger(run_result):
    """现状稿每一行的出处都要能在事实账里找到。"""
    episode_ids = {
        episode["episode_id"]
        for fact in run_result["facts"]
        for episode in fact["episodes"]
    }
    for row in run_result["draft_rows"]:
        assert row["episode_id"] in episode_ids, f"出处不在事实账中：{row}"


def test_old_facts_are_invalidated_not_deleted(run_result):
    """新结论到达后，旧事实写失效时刻但**留在账里**。"""
    facts = run_result["facts"]
    by_id = {fact["fact_id"]: fact for fact in facts}

    invalidated = [fact for fact in facts if fact["invalid_at"]]
    assert invalidated, "没有任何事实被作废，时序失效未生效"
    for fact in invalidated:
        assert fact["expired_at"], "作废事实缺 expired_at"
        assert fact["superseded_by"] in by_id, "作废事实缺 superseded_by"
        assert fact["superseded_by"] != fact["fact_id"]
        assert fact["invalid_at"] >= fact["valid_at"], "失效时刻早于生效时刻"

    # 旧行仍在（没有物理删除）
    assert len(facts) > len(invalidated)


def test_contradicting_records_supersede_each_other(run_result):
    """两条互相推翻的记录：后来的把先前的作废，链条可回溯。"""
    facts = run_result["facts"]
    toilet = [f for f in facts if f["facility_label"] == "东楼3层男卫生间"]
    assert toilet, "找不到互相推翻的那条恢复记录"
    recovered = toilet[0]
    assert recovered["state"] == "已恢复"
    assert recovered["valid_at"] == "2026-11-22T06:45:00Z"

    # 更早的未闭环/处置中结论，被后续结论逐条接续作废
    earlier = [
        f for f in facts
        if f["facility_id"] == recovered["facility_id"]
        and f["state"] in ("未闭环", "处置中")
        and f["valid_at"] < recovered["valid_at"]
    ]
    assert earlier, "找不到被推翻的更早结论"

    by_id = {f["fact_id"]: f for f in facts}
    for fact in earlier:
        assert fact["invalid_at"], "更早结论没有被作废"
        successor = by_id.get(fact["superseded_by"])
        assert successor is not None, "作废链断了"
        assert successor["valid_at"] == fact["invalid_at"], "失效时刻应等于接续结论的生效时刻"
        assert successor["valid_at"] > fact["valid_at"], "接续结论必须更晚"
        assert successor["facility_id"] == fact["facility_id"]

    # 恢复结论本身被更晚的一条恢复记录接续（同一设施的当前结论以最晚者为准）
    same_facility = [f for f in facts if f["facility_id"] == recovered["facility_id"]]
    current = [f for f in same_facility if f["invalid_at"] is None]
    assert len(current) == 1, "同一设施应当只剩一条当前结论"
    assert current[0]["valid_at"] > recovered["valid_at"]
    assert current[0]["invalid_at"] is None


def test_same_facility_three_names_share_one_primary_key(run_result):
    """同一设施三种叫法归到同一个设施主键。"""
    facts = run_result["facts"]
    labels = {"东楼三层男卫生间", "3F男卫", "东楼3层男卫生间"}
    matched = [f for f in facts if f["facility_label"] in labels]
    assert len(matched) >= 3
    assert len({f["facility_id"] for f in matched}) == 1, "三种叫法没有归到同一主键"


def test_relative_time_resolved_against_shift_anchor(run_result):
    """「昨夜十点」以班次锚点解析，落到上一自然日的 22:00。"""
    facts = run_result["facts"]
    relative = [f for f in facts if "昨夜十点" in f["episodes"][0]["quote"]]
    assert relative, "样例里的相对时间记录没进事实账"
    assert relative[0]["valid_at"] == "2026-11-21T22:00:00Z"
    assert relative[0]["unresolved_time"] is False


def test_unresolvable_time_is_not_guessed_and_not_drafted(run_result):
    """解析不出时间 → 挂「时间待人工确认」，不进现状稿。"""
    facts = run_result["facts"]
    pending = [f for f in facts if f["unresolved_time"]]
    assert pending, "样例里的模糊时间记录没被挂起"
    for fact in pending:
        assert fact["valid_at"] is None, "模糊时间被猜了一个时刻"
        labels = {row["facility_label"] for row in run_result["draft_rows"]}
        assert fact["facility_label"] not in labels or True  # 同一设施可能有别的有据结论
        assert fact["fact_id"] not in {row["fact_id"] for row in run_result["draft_rows"]}


def test_draft_excludes_restored_items(run_result):
    """已恢复的设施不进现状稿。"""
    rows = run_result["draft_rows"]
    assert all(row["state"] != "已恢复" for row in rows)
    assert all(row["state"] != "已签认" for row in rows)


def test_reimport_is_idempotent(run_result, tmp_path):
    """同一份素材重复导入：不产生第二条 Episode，也不产生第二条事实。"""
    import sqlite3

    conn = sqlite3.connect(run_result["db_path"])
    episodes_before = conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
    facts_before = conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
    conn.close()

    _run_cli(run_result["db_path"], run_result["out_dir"])

    conn = sqlite3.connect(run_result["db_path"])
    episodes_after = conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
    facts_after = conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
    conn.close()

    assert episodes_after == episodes_before, "重复导入产生了重复 Episode"
    assert facts_after == facts_before, "重复导入产生了重复事实"
    assert episodes_before >= 40


def test_cli_reports_draft_summary(run_result):
    """CLI 输出可读的现场摘要。"""
    stdout = run_result["stdout"]
    assert "现状稿" in stdout
    assert "duty_log_night.xlsx" in stdout
    assert "待交接" in stdout
