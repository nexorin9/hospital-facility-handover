"""导入幂等与断点续跑（T21）。

同一份素材重复导入不得产生第二条 Episode，也不得产生第二条事实。幂等键
``episode_id`` 在取数层生成；事实唯一键 = facility_id + state + valid_at + source episode_id。
导入清单 ``reports/ingest-manifest.json`` 记录批次、各形态条数、跳过与错误条数，
支持按 manifest 状态断点续跑。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from ..facts.extract import extract_from_episode
from ..facts.store import write_fact
from ..models import Episode
from ..storage.db import connect, insert_episode


@dataclass
class Manifest:
    batch_ref: str
    source_kind: str = ""
    seen: int = 0
    inserted: int = 0
    skipped: int = 0
    facts: int = 0
    errors: int = 0
    done_episode_ids: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def to_dict(self) -> dict:
        return {
            "batch_ref": self.batch_ref, "source_kind": self.source_kind,
            "seen": self.seen, "inserted": self.inserted, "skipped": self.skipped,
            "facts": self.facts, "errors": self.errors,
            "done_episode_ids": self.done_episode_ids, "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Manifest":
        m = cls(batch_ref=data["batch_ref"])
        for k in ("source_kind", "seen", "inserted", "skipped", "facts", "errors",
                  "done_episode_ids", "created_at"):
            if k in data:
                setattr(m, k, data[k])
        return m


def load_manifest(path: str | Path) -> Manifest | None:
    p = Path(path)
    if not p.exists():
        return None
    return Manifest.from_dict(json.loads(p.read_text(encoding="utf-8")))


def save_manifest(manifest: Manifest, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def import_episodes(
    db_path: str | Path,
    episodes: Iterable[Episode],
    *,
    batch_ref: str,
    manifest_path: str | Path,
    resume: bool = False,
) -> Manifest:
    """把 Episode 流导入事实账，按 episode_id 幂等去重。"""
    previous = load_manifest(manifest_path) if resume else None
    done = set(previous.done_episode_ids) if previous else set()
    manifest = Manifest(batch_ref=batch_ref, done_episode_ids=sorted(done))
    if previous:
        manifest.inserted = previous.inserted
        manifest.skipped = previous.skipped
        manifest.facts = previous.facts

    conn = connect(db_path)
    try:
        for ep in episodes:
            manifest.seen += 1
            if ep.episode_id in done:
                manifest.skipped += 1
                continue
            try:
                if insert_episode(conn, ep):
                    manifest.inserted += 1
                    extracted = extract_from_episode(ep)
                    if extracted is not None:
                        write_fact(conn, extracted)
                        manifest.facts += 1
                else:
                    manifest.skipped += 1
                manifest.done_episode_ids.append(ep.episode_id)
                done.add(ep.episode_id)
            except Exception:
                manifest.errors += 1
        save_manifest(manifest, manifest_path)
        return manifest
    finally:
        conn.close()
