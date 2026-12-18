"""环境变量凭据位与路径配置。

所有端点、凭据与目录均从环境变量读取，代码里**没有硬编码密钥**。
启动自检 :func:`check_config` 给出可读的缺项提示，供 CLI ``doctor`` 与桌面外壳复用。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

#: 全部凭据位 / 配置项：默认值（敏感项一律空串，绝不写死）
ENV_DEFAULTS: dict[str, str] = {
    "ITSM_API_TOKEN": "",
    "ASSET_API_TOKEN": "",
    "LEDGER_DSN": "",
    "LLM_BASE_URL": "",
    "LLM_API_KEY": "",
    "LLM_MODEL": "",
    "LLM_TIMEOUT": "30",
    "LLM_MAX_RETRIES": "2",
    "HANDS_ON_BASE_URL": "",
    "HANDS_ON_ASSET_URL": "",
    "HANDS_ON_INBOX": "inbox",
}

#: 敏感凭据位（不得出现在日志 / 导出 / 报错里）
SECRET_KEYS = ("ITSM_API_TOKEN", "ASSET_API_TOKEN", "LLM_API_KEY")


@dataclass
class Config:
    itsm_api_token: str = ""
    asset_api_token: str = ""
    ledger_dsn: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: float = 30.0
    llm_max_retries: int = 2
    hands_on_base_url: str = ""
    hands_on_asset_url: str = ""
    hands_on_inbox: str = "inbox"
    db_path: str = "data/handover.db"
    out_dir: str = "out"

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "Config":
        env = environ if environ is not None else dict(os.environ)

        def _get(key: str) -> str:
            return env.get(key, ENV_DEFAULTS[key])

        try:
            timeout = float(_get("LLM_TIMEOUT"))
        except ValueError:
            timeout = 30.0
        try:
            retries = int(_get("LLM_MAX_RETRIES"))
        except ValueError:
            retries = 2
        return cls(
            itsm_api_token=_get("ITSM_API_TOKEN"),
            asset_api_token=_get("ASSET_API_TOKEN"),
            ledger_dsn=_get("LEDGER_DSN"),
            llm_base_url=_get("LLM_BASE_URL"),
            llm_api_key=_get("LLM_API_KEY"),
            llm_model=_get("LLM_MODEL"),
            llm_timeout=timeout,
            llm_max_retries=retries,
            hands_on_base_url=_get("HANDS_ON_BASE_URL"),
            hands_on_asset_url=_get("HANDS_ON_ASSET_URL"),
            hands_on_inbox=_get("HANDS_ON_INBOX"),
        )

    @property
    def inbox_path(self) -> Path:
        return Path(self.hands_on_inbox)


def check_config(config: Config | None = None) -> list[str]:
    """返回缺失配置项的可读提示列表（空列表表示齐全）。

    模型端点与业务端点允许在纯离线演示 / 测试中缺省，因此对它们的缺项只提示
    「功能将降级 / 不可写回」，不视为致命错误——具体策略由调用方决定。
    """
    cfg = config or Config.from_env()
    missing: list[str] = []
    if not cfg.llm_base_url:
        missing.append("LLM_BASE_URL 未设置：模型抽取将走规则降级路径")
    if not cfg.itsm_api_token:
        missing.append("ITSM_API_TOKEN 未设置：写回工单系统不可用")
    if not cfg.asset_api_token:
        missing.append("ASSET_API_TOKEN 未设置：资产台账别名同步不可用")
    return missing


def redact(text: str, config: Config | None = None) -> str:
    """把文本里出现的凭据字面量替换为 ``***``，供日志与报错输出前调用。"""
    cfg = config or Config.from_env()
    result = text
    for value in (cfg.itsm_api_token, cfg.asset_api_token, cfg.llm_api_key):
        if value:
            result = result.replace(value, "***")
    return result


@dataclass
class ConfigReport:
    """启动自检的报告（CLI doctor 与桌面外壳复用）。"""

    ok: bool
    missing: list[str] = field(default_factory=list)
    db_writable: bool = False


def doctor_report(db_path: str, environ: dict[str, str] | None = None) -> ConfigReport:
    """汇总配置缺项与本机数据库可写性（不发起任何端点网络请求）。"""
    cfg = Config.from_env(environ)
    missing = check_config(cfg)
    path = Path(db_path)
    writable = False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        probe = path.parent / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        writable = True
    except OSError:
        writable = False
    return ConfigReport(ok=not missing and writable, missing=missing, db_writable=writable)
