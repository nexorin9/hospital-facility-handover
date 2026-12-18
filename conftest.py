"""pytest 全局配置。

把临时目录根指到项目内 ``.pytest_tmp/``，避开某些受限环境下
系统临时目录不可重复 mkdir 的问题；该目录由 .gitignore 排除。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent / ".pytest_tmp"
_ROOT.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_ROOT)
