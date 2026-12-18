"""``python -m hospital_handover`` 入口：启动桌面常驻外壳。

桌面外壳（托盘 + 主窗口）随界面任务提供；在此之前，本命令给出可执行的替代路径，
不静默退出。
"""

from __future__ import annotations

import sys


def main() -> int:
    try:
        from .ui.app import run  # 桌面外壳
    except ImportError:
        print(
            "桌面外壳尚未随本版本提供。\n"
            "运维排障请用：python -m hospital_handover.cli draft --inbox tests/samples "
            "--as-of 2026-11-22T08:00:00",
            file=sys.stderr,
        )
        return 2
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
