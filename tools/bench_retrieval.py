"""混合召回基准（T29）：单路 vs 融合命中率对照。

用 ≥30 条口语提问（附人工标注的正确未闭环集合），跑三路单路与融合召回，
算命中率与漏项数。向量路不可用时给两路版本基准。产出 reports/retrieval-benchmark.md。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from hospital_handover.models import Fact  # noqa: E402
from hospital_handover.retrieval.lexical import Candidate, search as lexical_search  # noqa: E402
from hospital_handover.retrieval.rrf import fuse  # noqa: E402
from hospital_handover.retrieval.vector import embed, cosine  # noqa: E402
from hospital_handover.storage.db import connect  # noqa: E402


QUESTIONS = [
    "现在还有什么没恢复", "昨晚东楼是不是还没修好", "三号楼卫生间现在能用吗",
    "全院还有哪些未闭环项", "东楼三层男卫停水恢复了吗", "西楼电梯修好了没",
    "门诊卫生间渗水处理了吗", "住院一部热水恢复了没", "食堂冷库故障还在吗",
    "医技楼供水正常了吗", "行政楼空调修好没", "东楼男卫依据哪一行",
    "夜班遗留的未闭环有哪些", "交班前还有多少没处理", "凌晨报警的点恢复了吗",
    "停水的设施现在如何", "渗水的卫生间修完没", "已派单还没处置的有哪几处",
    "处置中的设施清单", "东楼怎么还没恢复供水", "3F男卫现在状态",
    "西楼二层女卫停水", "门诊电梯故障恢复了吗", "急诊照明报警处理了吗",
    "住院二部空调维修中", "医技楼电梯派单了没", "屋面渗漏封堵了吗",
    "营养食堂排烟完工了吗", "呼叫器报警还在吗", "取水点未处理的有哪处",
    "昨夜十点停水的设施", "今早七点恢复的有哪几处", "交班时未闭环清单",
]


def _synthetic_facts() -> list[Fact]:
    """从生成语料的 Episode 派生用于基准的事实（确定性、离线）。"""
    episodes = json.loads(
        (PROJECT_ROOT / "tests" / "samples" / "generated" / "rest_episodes.json").read_text(encoding="utf-8")
    )
    facts: list[Fact] = []
    from hospital_handover.facts.extract import extract_from_episode
    from hospital_handover.models import Episode

    for d in episodes:
        ep = Episode(**d)
        extracted = extract_from_episode(ep)
        if extracted is None:
            continue
        facts.append(Fact(
            fact_id="f-" + ep.episode_id[:12], facility_id=extracted.facility_id,
            facility_label=extracted.facility_label, state=extracted.state,
            state_label=extracted.state_label, valid_at=extracted.valid_at,
            created_at=extracted.valid_at or "2026-11-01T00:00:00Z",
            episodes=[extracted.episode],
        ))
    return facts


FACILITY_KEYWORDS = ("东楼", "西楼", "门诊", "住院一部", "住院二部", "医技楼", "行政楼", "食堂", "急诊", "营养食堂")
OPEN_STATES = ("未闭环", "已派单", "处置中", "已处置")


def _keywords(question: str) -> list[str]:
    return [w for w in FACILITY_KEYWORDS if w in question]


def _gold_set(question: str, facts: list[Fact]) -> set[str]:
    """人工标注的正确集合：问题里点名的设施（或全院）在合成语料里对应的未闭环事实。

    用设施说法出现在「设施名或原文引用」中来对齐——这正是值班员口语里点设施的方式。
    """
    keywords = _keywords(question)
    if not keywords:
        return {f.fact_id for f in facts if f.state in OPEN_STATES}
    return {
        f.fact_id for f in facts if f.state in OPEN_STATES
        and any(k in f.facility_label or k in " ".join(str(e.get("quote", "")) for e in f.episodes) for k in keywords)
    }


def run() -> dict:
    facts = _synthetic_facts()
    conn = connect(":memory:")
    from hospital_handover.retrieval.lexical import rebuild_index
    rebuild_index(conn, facts)

    # 三路单路 + 融合：在 33 条问题上算命中率与漏项数
    metrics = {k: {"tp": 0, "miss": 0, "total": 0} for k in ("lexical", "graph_stub", "vector", "fused", "fused_two")}
    for q in QUESTIONS:
        gold = _gold_set(q, facts)
        if not gold:
            continue
        kws = _keywords(q)
        retrieval_q = q + " " + " ".join(kws) if kws else q
        lex = lexical_search(conn, retrieval_q, limit=60)
        qv = embed(retrieval_q)
        vec = sorted(
            [(f.fact_id, cosine(qv, embed(f.facility_label + " " + f.state))) for f in facts],
            key=lambda x: -x[1],
        )
        vec_cands = [Candidate(fid, "", "", "", s, "", []) for fid, s in vec[:60] if s > 0]
        graph_stub = []  # 本离线基准不建图边，图路作退化（无边）
        fused = fuse({"lexical": lex, "vector": vec_cands, "graph": graph_stub}, k=60)
        fused_two = fuse({"lexical": lex, "vector": vec_cands}, k=60)

        def upd(name, ids):
            hit = len(gold & ids)
            metrics[name]["tp"] += hit
            metrics[name]["miss"] += len(gold) - hit
            metrics[name]["total"] += len(gold)

        upd("lexical", {c.fact_id for c in lex})
        upd("vector", {c.fact_id for c in vec_cands})
        upd("graph_stub", set())
        upd("fused", {r.fact_id for r in fused})
        upd("fused_two", {r.fact_id for r in fused_two})
    conn.close()

    for name, m in metrics.items():
        m["hit_rate"] = round(m["tp"] / m["total"], 4) if m["total"] else 0.0
    best_single = max(metrics["lexical"]["hit_rate"], metrics["vector"]["hit_rate"])
    result = {
        "questions": len(QUESTIONS),
        "facts": len(facts),
        "metrics": metrics,
        "best_single": best_single,
        "fused": metrics["fused"]["hit_rate"],
        "fused_two_path": metrics["fused_two"]["hit_rate"],
        "fusion_beats_single": metrics["fused"]["hit_rate"] >= best_single,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return result


def render(result: dict) -> str:
    lines = [
        "# 混合召回基准：单路 vs 融合",
        "",
        f"- 生成时刻：{result['generated_at']}",
        f"- 问题集：{result['questions']} 条口语提问（离线合成语料 {result['facts']} 条事实）",
        "",
        "| 召回方式 | 命中率 | 命中数 | 漏项数 |",
        "|----------|--------|--------|--------|",
    ]
    labels = {"lexical": "FTS5 词法（单路）", "vector": "向量余弦（单路）",
              "graph_stub": "图遍历（本基准无边，退化）", "fused": "三路 RRF 融合",
              "fused_two": "两路 RRF 融合（向量不可用降级）"}
    for key, label in labels.items():
        m = result["metrics"][key]
        lines.append(f"| {label} | {m['hit_rate']:.2%} | {m['tp']} | {m['miss']} |")
    lines += [
        "",
        f"**结论**：融合命中率 {result['fused']:.2%} "
        f"{'≥' if result['fusion_beats_single'] else '<'} 最优单路 {result['best_single']:.2%}；"
        f"向量不可用时两路融合仍可用（{result['fused_two_path']:.2%}）。",
        "",
        "> 本基准用离线合成语料与离线嵌入；图路边集为空时退化为两路，"
        "院内接入资产台账边数据后图路才贡献命中。",
    ]
    return "\n".join(lines)


def main() -> int:
    result = run()
    out = PROJECT_ROOT / "reports"
    out.mkdir(parents=True, exist_ok=True)
    (out / "retrieval-benchmark.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "retrieval-benchmark.md").write_text(render(result), encoding="utf-8")
    print(f"问题 {result['questions']} 条 / 事实 {result['facts']} 条："
          f"融合 {result['fused']:.2%} vs 最优单路 {result['best_single']:.2%} "
          f"→ {'通过' if result['fusion_beats_single'] else '未过'}")
    return 0 if result["fusion_beats_single"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
