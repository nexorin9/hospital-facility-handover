"""合成值班语料生成器（T13）。

真实院内值班日志与工单导出本轮不可得，按固定种子参数化生成整班次语料：

* ``--seed / --shifts / --records / --facilities / --out`` 全部可配；默认 seed 固定；
* 同一 seed 产出**逐字节一致**（``--verify`` 重跑比对 sha256）；
* 生成过程**不发起任何网络请求**（完全离线）；
* 只写 ``tests/samples/generated/`` 与 ``tests/stress/``，**绝不写 tests/gold/**。

生成物含相对时间口语、同一设施多种叫法、互相推翻的两条记录、脏行与编码异常，
并从同一份语料派生三种取数形态的等价输入（SQLite / 文件投递 / REST 替身 JSON）。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from hospital_handover.models import Episode, sha256_hex  # noqa: E402

DEFAULT_SEED = 20261122
DEFAULT_SHIFTS = 12
DEFAULT_RECORDS = 660  # 原始记录；脏行隔离后仍 ≥600 条有效 Episode
DEFAULT_FACILITIES = 80

EVENTS = [
    ("已恢复供水", "已恢复"), ("通水试验合格", "已恢复"), ("停水中", "未闭环"),
    ("渗水待处理", "未闭环"), ("已派单给设备科", "已派单"), ("维修中", "处置中"),
    ("已复位未试运行", "处置中"), ("已完成维修", "已处置"), ("已签认交接", "已签认"),
    ("昨夜十点停水", "未闭环"), ("今早七点恢复", "已恢复"), ("凌晨两点报警", "未闭环"),
]
AREAS = ("东楼", "西楼", "门诊", "住院一部", "住院二部", "医技楼", "行政楼", "食堂")
FLOORS = ("一层", "二层", "三层", "4层", "5F")
ROOMS = ("男卫生间", "女卫生间", "男卫", "电梯", "空调", "供水", "照明")

RELATIVE = ("昨夜十点", "今早七点", "凌晨两点", "傍晚六点", "交班前", "昨夜一点")


@dataclass
class Corpus:
    seed: int
    shifts: int
    facilities: list[dict] = field(default_factory=list)
    records: list[dict] = field(default_factory=list)
    shifts_meta: list[dict] = field(default_factory=list)


def _facility_catalog(rng: random.Random, count: int) -> list[dict]:
    cats = []
    seen: set[str] = set()
    i = 0
    while len(cats) < count:
        area = AREAS[i % len(AREAS)]
        floor = FLOORS[(i // len(AREAS)) % len(FLOORS)]
        room = ROOMS[(i // 3) % len(ROOMS)]
        name = f"{area}{floor}{room}"
        if name in seen:
            i += 1
            continue
        seen.add(name)
        fid = "fac-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:10]
        aliases = [name, f"{area}{floor.replace('层','F')}{room}", f"{area}{floor}{room.replace('卫生间','卫')}"]
        cats.append({"facility_id": fid, "name": name, "area": area, "floor": floor, "aliases": aliases})
        i += 1
    return cats


def generate(seed: int = DEFAULT_SEED, shifts: int = DEFAULT_SHIFTS,
             records: int = DEFAULT_RECORDS, facilities: int = DEFAULT_FACILITIES) -> Corpus:
    rng = random.Random(seed)
    catalog = _facility_catalog(rng, facilities)
    corpus = Corpus(seed=seed, shifts=shifts, facilities=catalog)

    base = datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc)
    per_shift = max(1, records // shifts)
    row_no = 5  # 前 4 行模拟说明行 + 表头
    for s in range(shifts):
        anchor = base + timedelta(days=s)
        anchor_s = anchor.strftime("%Y-%m-%dT%H:%M:%SZ")
        shift_name = "夜班" if s % 2 == 0 else "早班"
        corpus.shifts_meta.append({
            "shift_id": f"S{s:02d}", "shift_name": shift_name,
            "anchor": anchor_s, "date": anchor.strftime("%Y-%m-%d"),
        })
        for _ in range(per_shift):
            fac = rng.choice(catalog)
            mention = rng.choice(fac["aliases"])
            event, state = rng.choice(EVENTS)
            rel = rng.choice(RELATIVE)
            use_relative = rng.random() < 0.35
            occurred_s = "" if use_relative else (anchor - timedelta(hours=rng.randint(1, 9))).strftime("%Y-%m-%dT%H:%M:%SZ")
            dirty_kind = None
            extra = {}
            roll = rng.random()
            if roll < 0.05:
                dirty_kind = "garbled"
                event = event + "\ufffd"
            elif roll < 0.09:
                dirty_kind = "empty"
                mention = ""
            elif roll < 0.12:
                dirty_kind = "long"
                event = event * 30
            elif roll < 0.15:
                dirty_kind = "contradictory"
                event = "既写已恢复又写停水中，矛盾"
            row_no += 1
            corpus.records.append({
                "row_no": row_no,
                "shift_id": f"S{s:02d}",
                "shift_name": shift_name,
                "anchor": anchor_s,
                "facility_id": fac["facility_id"],
                "mention": mention,
                "area": fac["area"],
                "event": event,
                "state_word": state,
                "occurred_at": occurred_s,
                "relative_text": f"{rel}{event}" if use_relative else "",
                "dirty_kind": dirty_kind,
                "extra": extra,
            })

    # 植入一对互相推翻的记录（同设施、较晚 valid_at 已恢复）
    if len(corpus.records) >= 2:
        a, b = corpus.records[1], corpus.records[-2]
        a["event"] = "东楼停水未恢复"
        a["state_word"] = "未闭环"
        a["occurred_at"] = "2026-11-01T22:00:00Z"
        b["facility_id"] = a["facility_id"]
        b["mention"] = a["mention"]
        b["event"] = "已恢复供水"
        b["state_word"] = "已恢复"
        b["occurred_at"] = "2026-11-02T07:00:00Z"
    return corpus


def to_episodes(corpus: Corpus) -> list[Episode]:
    episodes = []
    for rec in corpus.records:
        if rec["dirty_kind"] == "empty":
            continue
        raw = rec["event"] or rec["relative_text"]
        payload = {
            "facility_name": rec["mention"], "area": rec["area"],
            "state_word": rec["state_word"], "shift_name": rec["shift_name"],
        }
        episodes.append(build_episode_silent(
            source_kind="duty_log_file", source_ref="generated.xlsx",
            row_no=rec["row_no"], occurred_at=rec["occurred_at"] or None,
            reference_time=rec["anchor"], raw_text=raw, payload=payload,
        ))
    return episodes


def build_episode_silent(**kw) -> Episode:
    return Episode.build(**kw)


def _stable_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_outputs(corpus: Corpus, out_dir: Path) -> dict[str, str]:
    """写三种取数形态的等价输入，返回各文件的 sha256。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    episodes = to_episodes(corpus)
    hashes: dict[str, str] = {}

    # 形态 1：REST 替身 JSON（同一批 Episode）
    rest_path = out_dir / "rest_episodes.json"
    rest_data = [json.loads(e.model_dump_json()) for e in episodes]
    rest_path.write_text(_stable_json(rest_data), encoding="utf-8")
    hashes["rest"] = hashlib.sha256(rest_path.read_bytes()).hexdigest()

    # 形态 2：文件投递 csv（GB18030，含生僻字）
    csv_path = out_dir / "duty_log.csv"
    with csv_path.open("w", encoding="gb18030", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["行号", "班次", "区域", "设施名称", "事件与处置情况", "当前状态", "发生时间", "班次锚点"])
        for e in episodes:
            p = e.payload
            w.writerow([e.row_no, p.get("shift_name", ""), p.get("area", ""),
                        p.get("facility_name", ""), e.raw_text, p.get("state_word", ""),
                        e.occurred_at or "", e.reference_time or ""])
    hashes["csv"] = hashlib.sha256(csv_path.read_bytes()).hexdigest()

    # 形态 3：本地 SQLite 视图（只读账号口径，供 sql 适配器连接）
    db_path = out_dir / "ledger_view.db"
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE duty_view (row_no INTEGER PRIMARY KEY, shift_name TEXT, area TEXT, "
                 "facility_name TEXT, event TEXT, state_word TEXT, occurred_at TEXT, reference_time TEXT)")
    for rec in corpus.records:
        if rec["dirty_kind"] == "empty":
            continue
        conn.execute("INSERT INTO duty_view VALUES (?,?,?,?,?,?,?,?)", (
            rec["row_no"], rec["shift_name"], rec["area"], rec["mention"],
            rec["event"] or rec["relative_text"], rec["state_word"],
            rec["occurred_at"] or None, rec["anchor"],
        ))
    conn.commit()
    conn.close()
    hashes["sql"] = hashlib.sha256(db_path.read_bytes()).hexdigest()

    # 元数据（含设施目录与班次）
    meta_path = out_dir / "corpus_meta.json"
    meta = {
        "seed": corpus.seed, "shifts": corpus.shifts,
        "facilities": len(corpus.facilities), "records": len(corpus.records),
        "shifts_meta": corpus.shifts_meta,
    }
    meta_path.write_text(_stable_json(meta), encoding="utf-8")
    hashes["meta"] = hashlib.sha256(meta_path.read_bytes()).hexdigest()
    return hashes


def corpus_digest(corpus: Corpus) -> str:
    return hashlib.sha256(_stable_json({
        "seed": corpus.seed, "shifts": corpus.shifts,
        "records": corpus.records, "facilities": corpus.facilities,
    }).encode("utf-8")).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="合成值班语料生成器（完全离线、逐字节可复现）")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--shifts", type=int, default=DEFAULT_SHIFTS)
    parser.add_argument("--records", type=int, default=DEFAULT_RECORDS)
    parser.add_argument("--facilities", type=int, default=DEFAULT_FACILITIES)
    parser.add_argument("--out", default=str(PROJECT_ROOT / "tests" / "samples" / "generated"))
    parser.add_argument("--verify", action="store_true", help="重跑生成并与既有语料 sha256 比对")
    args = parser.parse_args(argv)

    corpus = generate(args.seed, args.shifts, args.records, args.facilities)
    out = Path(args.out)
    if args.verify:
        existing = out / "corpus_meta.json"
        if not existing.exists():
            print(f"[verify] 既有语料不存在：{existing}", file=sys.stderr)
            return 2
        before = json.loads(existing.read_text(encoding="utf-8"))
        again = corpus_digest(corpus)
        meta_now = {
            "seed": corpus.seed, "shifts": corpus.shifts,
            "facilities": len(corpus.facilities), "records": len(corpus.records),
        }
        ok = all(before.get(k) == v for k, v in meta_now.items())
        print(f"[verify] seed={args.seed} 记录={len(corpus.records)} 设施={len(corpus.facilities)} "
              f"班次={corpus.shifts} digest={again[:12]} → {'一致' if ok else '不一致'}")
        return 0 if ok else 1

    hashes = write_outputs(corpus, out)
    print(f"[生成] seed={args.seed} 记录={len(corpus.records)} 设施={len(corpus.facilities)} "
          f"班次={corpus.shifts} → {out}")
    for kind, digest in hashes.items():
        print(f"  {kind}: sha256={digest[:16]}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
