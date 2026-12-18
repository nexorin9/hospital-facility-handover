-- 院区设施状态检索与交接系统 · 本机 SQLite 结构
-- 建表语句全部幂等；迁移版本记在 schema_meta。
-- 事实与出处只增不改：旧事实被新事实推翻时写 invalid_at / expired_at，不物理删除。

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- 归一后的原始记录（三条取数路共用的内部结构）
CREATE TABLE IF NOT EXISTS episodes (
    episode_id     TEXT PRIMARY KEY,          -- sha256(source_kind|source_ref|row_no|content_hash)
    source_kind    TEXT NOT NULL,             -- work_order / facility_ledger / duty_log_file / inspection_file
    source_ref     TEXT NOT NULL,             -- 文件名 / 工单号 / 视图名
    row_no         INTEGER,                   -- 文件投递路必填：回指原始行号
    occurred_at    TEXT,                      -- 原始时刻（ISO-8601）
    reference_time TEXT,                      -- 班次锚点（ISO-8601）；NULL 表示班次待确认
    raw_text       TEXT NOT NULL,             -- 原文片段
    payload        TEXT NOT NULL,             -- JSON：来源已有的结构化字段
    ingested_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_episodes_source ON episodes(source_kind, source_ref);
CREATE INDEX IF NOT EXISTS idx_episodes_ref_time ON episodes(reference_time);

-- 状态事实：设施在某个时间窗内的状态 + 出处链
CREATE TABLE IF NOT EXISTS facts (
    fact_id         TEXT PRIMARY KEY,
    facility_id     TEXT NOT NULL,
    facility_label  TEXT NOT NULL,
    state           TEXT NOT NULL,            -- 未闭环/已派单/处置中/已处置/已恢复/已签认
    state_label     TEXT NOT NULL,
    valid_at        TEXT,                     -- 事实成立时刻
    invalid_at      TEXT,                     -- 事实不再成立时刻（被更新的事实写入）
    expired_at      TEXT,                     -- 事实被作废的时刻
    reference_time  TEXT,                     -- 班次锚点
    episodes        TEXT NOT NULL,            -- JSON 数组：episode_id / source_ref / row_no / quote
    superseded_by   TEXT,                     -- 推翻本事实的新事实 id
    unresolved_time INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_facts_facility ON facts(facility_id);
CREATE INDEX IF NOT EXISTS idx_facts_valid_at ON facts(valid_at);
CREATE INDEX IF NOT EXISTS idx_facts_state ON facts(state);

-- FTS5 词法召回虚表：索引原文 / 设施名 / 状态词（中文按 bigram 切分后写入）
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
    fact_id UNINDEXED,
    text,
    facility_label,
    state_word,
    tokenize='unicode61 remove_diacritics 0'
);

-- 设施主数据（权威主键来自资产台账同步）
CREATE TABLE IF NOT EXISTS facilities (
    facility_id   TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    area          TEXT,
    floor         TEXT,
    pipeline      TEXT,
    synced_at     TEXT
);

-- 别名映射：归一后的说法 → facility_id；confirmed=0 表示经验推断待确认
CREATE TABLE IF NOT EXISTS alias_map (
    alias_key     TEXT NOT NULL,
    facility_id   TEXT NOT NULL,
    raw_mention   TEXT,
    source        TEXT NOT NULL DEFAULT 'asset_ledger',
    confirmed     INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    PRIMARY KEY (alias_key, facility_id)
);
CREATE INDEX IF NOT EXISTS idx_alias_facility ON alias_map(facility_id);
CREATE INDEX IF NOT EXISTS idx_alias_key ON alias_map(alias_key);

-- 一对多歧义待确认区
CREATE TABLE IF NOT EXISTS pending_ambiguity (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_mention   TEXT NOT NULL,
    alias_key     TEXT NOT NULL,
    candidates    TEXT NOT NULL,
    basis         TEXT,
    resolved      INTEGER NOT NULL DEFAULT 0,
    chosen_id     TEXT,
    created_at    TEXT NOT NULL
);

-- 设施邻接边（同区域 / 同管线 / 同楼层），供递归 CTE 图遍历
CREATE TABLE IF NOT EXISTS facility_edges (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    src           TEXT NOT NULL,
    dst           TEXT NOT NULL,
    relation      TEXT NOT NULL,
    UNIQUE(src, dst, relation)
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON facility_edges(src);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON facility_edges(dst);

-- 交接批次与回执（只增不改状态流转）
CREATE TABLE IF NOT EXISTS handovers (
    batch_ref     TEXT PRIMARY KEY,
    handover_date TEXT NOT NULL,
    shift_id      TEXT NOT NULL,
    acknowledged_by TEXT NOT NULL,
    received_by   TEXT NOT NULL,
    items         TEXT NOT NULL,
    receipt       TEXT,
    status        TEXT NOT NULL,       -- pending / sending / receipted / failed / queued
    retry_count   INTEGER NOT NULL DEFAULT 0,
    last_error    TEXT,
    idempotency_key TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_handovers_status ON handovers(status);

-- 幂等键 → 回执号映射
CREATE TABLE IF NOT EXISTS idempotency (
    idem_key   TEXT PRIMARY KEY,
    receipt    TEXT,
    kind       TEXT NOT NULL,          -- writeback / import
    created_at TEXT NOT NULL
);

-- 只增不改审计链
CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    category   TEXT NOT NULL,          -- fact_source / model_call / writeback / export
    ref_id     TEXT NOT NULL,
    payload    TEXT NOT NULL,          -- JSON，不含凭据原文
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_ref ON audit_log(ref_id);
CREATE INDEX IF NOT EXISTS idx_audit_category ON audit_log(category);
