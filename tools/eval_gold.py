"""在金标准上跑抽取内核，产出混淆矩阵报告（T8 / T11）。

用法::

    python tools/eval_gold.py --version v1 --out reports
    python tools/eval_gold.py --version v2 --out reports

判得对的口径：正样本期望具体状态；负样本期望「拒判」。
precision / recall 以「做出判定且正确」为 TP；拒判单列报告（无下限）。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from hospital_handover.model.kernel import Verdict, judge  # noqa: E402


def load_gold(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(cases: list[dict], version: str) -> dict:
    """计算混淆矩阵与三个数：precision / recall / 拒判率。"""
    tp = fp = tn = fn = 0
    errors: list[dict] = []
    for case in cases:
        v: Verdict = judge(case["input"], version=version)
        expected = case["expected_verdict"]
        is_neg = case["is_negative"]
        predicted = v.verdict
        if is_neg:
            if predicted == "拒判":
                tn += 1
            else:
                fp += 1
                errors.append({"case_id": case["case_id"], "expected": expected, "predicted": predicted,
                               "dimension": "应拒判却判定", "rule": v.rule_id})
        else:
            if predicted == "拒判":
                fn += 1
                errors.append({"case_id": case["case_id"], "expected": expected, "predicted": predicted,
                               "dimension": "拒判策略", "rule": v.error_code or ""})
            elif predicted == expected:
                tp += 1
            else:
                fp += 1
                fn += 1
                errors.append({"case_id": case["case_id"], "expected": expected, "predicted": predicted,
                               "dimension": "状态口径", "rule": v.rule_id})

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    total = len(cases)
    reject_rate = (tn + fn) / total if total else 0.0  # 所有判为拒判的比例
    return {
        "version": version,
        "total": total,
        "positive": sum(1 for c in cases if not c["is_negative"]),
        "negative": sum(1 for c in cases if c["is_negative"]),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "reject_rate": round(reject_rate, 4),
        "meets_threshold": precision >= 0.90 and recall >= 0.85,
        "errors": errors,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def render_markdown(result: dict) -> str:
    lines = [
        f"# 金标准混淆矩阵（内核 {result['version']}）",
        "",
        f"- 生成时刻：{result['generated_at']}",
        f"- 样本：{result['total']} 例（正 {result['positive']} / 负 {result['negative']}）",
        "",
        "| 指标 | 数值 | 门槛 | 结果 |",
        "|------|------|------|------|",
        f"| precision | {result['precision']:.2%} | ≥90% | {'通过' if result['precision']>=0.90 else '未过'} |",
        f"| recall | {result['recall']:.2%} | ≥85% | {'通过' if result['recall']>=0.85 else '未过'} |",
        f"| 拒判率 | {result['reject_rate']:.2%} | 仅报告，无下限 | — |",
        "",
        f"混淆矩阵：TP={result['tp']} FP={result['fp']} TN={result['tn']} FN={result['fn']}",
        "",
        "## 误判清单（按规则维度归因）",
        "",
    ]
    if result["errors"]:
        lines.append("| case_id | 期望 | 预测 | 归因维度 | 规则 |")
        lines.append("|---------|------|------|----------|------|")
        for e in result["errors"]:
            lines.append(f"| {e['case_id']} | {e['expected']} | {e['predicted']} | {e['dimension']} | {e['rule']} |")
    else:
        lines.append("无误判。")
    lines.append("")
    lines.append("> 判定只对 `tests/gold/` 人工标注夹具计算；`tests/stress/` 合成压力集不参与。")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="v2", choices=["v1", "v2"])
    parser.add_argument("--gold", default=str(PROJECT_ROOT / "tests" / "gold" / "cases.jsonl"))
    parser.add_argument("--out", default=str(PROJECT_ROOT / "reports"))
    args = parser.parse_args(argv)

    cases = load_gold(Path(args.gold))
    result = evaluate(cases, args.version)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    json_path = out / ("gold-matrix.json" if args.version == "v1" else "gold-matrix-v2.json")
    md_name = "gold-matrix.md" if args.version == "v1" else "gold-matrix-v2.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / md_name).write_text(render_markdown(result), encoding="utf-8")

    print(f"[{args.version}] precision={result['precision']:.2%} recall={result['recall']:.2%} "
          f"拒判率={result['reject_rate']:.2%} → {json_path.name} / {md_name}")
    return 0 if result["meets_threshold"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
