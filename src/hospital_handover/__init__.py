"""院区设施状态检索与交接系统。

把当班值班日志 / 工单导出 / 巡检记录归一为统一的 :class:`~hospital_handover.models.Episode`，
再抽取为**带有效期窗口与出处链**的状态事实（:class:`~hospital_handover.models.Fact`），
装配成逐条可回指原始单据行号的现状稿（:class:`~hospital_handover.models.FactResult`）。

产品形态：桌面常驻小工具；本包内 ``cli`` 为运维排障通道。
"""

__version__ = "0.1.0"
__all__ = ["__version__"]
