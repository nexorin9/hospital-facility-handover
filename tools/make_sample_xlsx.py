"""生成真实形态的值班日志样例 xlsx。

    python tools/make_sample_xlsx.py [--out tests/samples/duty_log_night.xlsx]

产出的表刻意保留院内导出表的脏形态，用来验证取数适配层：

* **多表头**：第 3 行分组表头（时间 / 设施位置 / 事件与处置 / 状态判定 / 登记 / 班次），
  第 4 行子表头（发生时间 / 记录时间 / 区域 / 设施名称 …）；
* **合并单元格**：区域列与事件列存在纵向合并，需按「首行取值」还原；
* **多班次混排**：同一文件里混着夜班与早班两段记录；
* **时间形态混杂**：真 datetime、文本日期、Excel 序列号三种都出现过；
* **脏行**：整行空、半行空（缺设施名称）、超长文本、生僻字；
* **院内口语**：「昨夜十点」「今早七点」；同一设施三种叫法；两条互相推翻的记录。
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import to_excel

NIGHT = "夜班"
DAY = "早班"
NIGHT_RECORDER = "张××（夜班值班员）"
DAY_RECORDER = "李××（早班值班员）"

TITLE = "临江中心医院 后勤总值班日志"
META = (
    "科室：后勤保障部 | 班次：夜班 2026-11-21 22:00—2026-11-22 08:00；"
    "早班 2026-11-22 08:00—2026-11-22 16:00 | 导出：后勤保障部值班室"
)

GROUP_HEADERS = ["时间", "设施位置", "事件与处置", "状态判定", "登记", "班次"]
GROUP_SPANS = [(1, 2), (3, 4), (5, 5), (6, 7), (8, 8), (9, 9)]
SUB_HEADERS = [
    "发生时间",
    "记录时间",
    "区域",
    "设施名称",
    "事件与处置情况",
    "当前状态",
    "是否恢复",
    "登记人",
    "班次",
]

LONG_TEXT = (
    "后勤仓库垭口门锁损坏，现场核实为锁芯卡簧断裂，无法用备用钥匙开启，"
    "已临时加挂挂锁并对门缝做封堵，夜间安排值守两人轮流看护；"
    "报修单已登记待后勤设备科明日带备件更换，更换后需连续试开三次确认无误并回填工单；"
    "另垭口外侧照明灯带同时不亮，因同一线路影响，一并列入待处理清单，避免重复派工；"
    "夜间无货物进出需求，已与仓库管理员确认次日八点前不得挪动物品，"
    "若夜间有紧急取药需求，须电话联系值班室由值守人员开门并登记；"
    "本条记录由夜班值班员登记，待早班交接时当面核对并共同签字确认，"
    "如交接时门锁仍未更换，则该项继续保留为未闭环，随下一班次继续跟踪至闭环为止；"
)


def row(
    t,
    rt,
    area,
    fac,
    ev,
    st,
    rf,
    shift,
    *,
    merge_area=False,
    merge_ev=False,
    raw_number=False,
    blank=False,
):
    return {
        "t": t,
        "rt": rt,
        "area": area,
        "fac": fac,
        "ev": ev,
        "st": st,
        "rf": rf,
        "shift": shift,
        "merge_area": merge_area,
        "merge_ev": merge_ev,
        "raw_number": raw_number,
        "blank": blank,
    }


def build_rows() -> list[dict]:
    """一整班次（约 48 行）的值班记录，含各类脏形态。"""
    return [
        # ---------------- 夜班 ----------------
        row(datetime(2026, 11, 21, 22, 35), datetime(2026, 11, 21, 22, 40), "东楼", "东楼三层男卫生间",
            "东楼三层男卫生间洗手池下方渗水，地面湿滑，已关闭进水角阀并设置警示牌",
            "停水中", "否", NIGHT),
        row(datetime(2026, 11, 21, 23, 10), datetime(2026, 11, 21, 23, 15), None, "东楼三层男卫生间",
            None, "停水中", "否", NIGHT, merge_area=True, merge_ev=True),
        row(datetime(2026, 11, 21, 23, 40), datetime(2026, 11, 21, 23, 45), "东楼", "东楼二层女卫生间",
            "东楼二层女卫生间管道检修停水，已通知门诊导医台发布提示",
            "停水中", "否", NIGHT),
        row("2026-11-21 23:55", datetime(2026, 11, 21, 23, 58), "西楼", "西楼一层大厅",
            "西楼一层大厅地面积水，保洁已放置警示围挡并安排吸干",
            "未闭环", "否", NIGHT),
        row(datetime(2026, 11, 22, 0, 20), datetime(2026, 11, 22, 0, 25), "南楼", "南楼坳配电间",
            "南楼坳配电间精密空调故障，机房温度升高，已通知后勤设备科",
            "故障未处理", "否", NIGHT),
        row(datetime(2026, 11, 22, 0, 45), datetime(2026, 11, 22, 0, 50), "西翼", "西翼沔门诊药房",
            "西翼沔门诊药房冷藏箱断电，已切换备用电源并登记温控",
            "处置中", "否", NIGHT),
        row(datetime(2026, 11, 22, 1, 10), datetime(2026, 11, 22, 1, 15), "北院", "北院澧污水井",
            "北院澧污水井泵房高水位报警，已联系市政排水并加派值守",
            "处置中", "否", NIGHT),
        row(datetime(2026, 11, 22, 1, 30), datetime(2026, 11, 22, 1, 35), "住院部", "住院部电梯厅",
            "住院部电梯厅门禁读卡器故障，改为人工值守登记放行",
            "处置中", "否", NIGHT),
        row(datetime(2026, 11, 22, 2, 5), datetime(2026, 11, 22, 2, 10), "影像楼", "医学影像楼一层机房",
            "医学影像楼一层机房空调冷凝水滴落机柜，已关机保护并登记",
            "未闭环", "否", NIGHT),
        row(datetime(2026, 11, 22, 2, 40), datetime(2026, 11, 22, 2, 45), "急诊", "急诊绿色通道",
            "急诊绿色通道照明灯具闪烁，已更换应急照明并待白天复装",
            "已处置", "否", NIGHT),
        row(datetime(2026, 11, 22, 3, 15), datetime(2026, 11, 22, 3, 20), "手术楼", "手术楼四层手术间3",
            "手术楼四层手术间3无影灯故障，已报设备科，备用灯已到位",
            "已派单", "否", NIGHT),
        row(datetime(2026, 11, 22, 3, 50), datetime(2026, 11, 22, 3, 55), "体检中心", "体检中心二层采血室",
            "体检中心二层采血室叫号屏黑屏，窗口改为人工叫号",
            "处置中", "否", NIGHT),
        row(datetime(2026, 11, 22, 4, 20), datetime(2026, 11, 22, 4, 25), "后勤仓库", "后勤仓库垭口",
            "后勤仓库垭口门锁损坏，已临时加挂锁具待更换锁芯",
            "未闭环", "否", NIGHT),
        row(datetime(2026, 11, 22, 4, 45), datetime(2026, 11, 22, 4, 50), "地下车库", "西楼地下车库",
            "西楼地下车库道闸抬杆异常，岗亭改为人工放行",
            "处置中", "否", NIGHT),
        row(datetime(2026, 11, 22, 5, 10), datetime(2026, 11, 22, 5, 15), "东楼", "东楼一层门诊大厅",
            "东楼一层门诊大厅导诊屏黑屏，改由导医人工引导",
            "处置中", "否", NIGHT),
        row(datetime(2026, 11, 22, 5, 35), datetime(2026, 11, 22, 5, 40), "南楼", "南楼二层护士站",
            "南楼二层护士站内网中断，已排查接入交换机端口",
            "处置中", "否", NIGHT),
        row(None, datetime(2026, 11, 22, 6, 0), "西楼", "西楼三层卫生间",
            "前些天西楼那个渗水还在反复，具体时间记不清了，需要现场再确认",
            "未闭环", "否", NIGHT),
        row(datetime(2026, 11, 22, 6, 30), datetime(2026, 11, 22, 6, 35), "东楼", "3F男卫",
            "3F男卫渗水点已封堵，观察中未做通水试验，暂不判定恢复",
            "处置中", "否", NIGHT),
        row(datetime(2026, 11, 22, 6, 45), datetime(2026, 11, 22, 6, 50), "东楼", "东楼3层男卫生间",
            "东楼3层男卫生间渗水已止，通水试验合格，供水正常",
            "已恢复", "是", NIGHT),
        row(datetime(2026, 11, 22, 7, 0), datetime(2026, 11, 22, 7, 5), "手术楼", "手术楼四层手术间3",
            "手术楼四层手术间3设备科已到现场，更换驱动电源中",
            "处置中", "否", NIGHT),
        row(datetime(2026, 11, 22, 7, 20), datetime(2026, 11, 22, 7, 25), "影像楼", "医学影像楼一层机房",
            "医学影像楼一层机房冷凝水管已封堵，机柜受潮检查中",
            "处置中", "否", NIGHT),
        row(None, None, None, None, None, None, None, None, blank=True),
        row(datetime(2026, 11, 22, 7, 40), datetime(2026, 11, 22, 7, 45), "急诊", None,
            "急诊分诊台桌面积水，未登记设施名称，待现场补录",
            None, None, NIGHT),
        row(to_excel(datetime(2026, 11, 21, 22, 0)), datetime(2026, 11, 22, 7, 50), "住院部", "住院部六层护士站",
            "住院部六层护士站呼叫器电池老化，已更换电池",
            "已处置", "否", NIGHT, raw_number=True),
        row(datetime(2026, 11, 22, 7, 55), datetime(2026, 11, 22, 8, 0), "后勤仓库", "后勤仓库垭口",
            LONG_TEXT, "未闭环", "否", NIGHT),
        # ---------------- 早班 ----------------
        row(None, datetime(2026, 11, 22, 8, 10), "门诊楼", "门诊楼三层标本暂存间",
            "昨夜十点门诊楼三层标本暂存间空调跳闸，室温超标，已通知设备科",
            "未闭环", "否", DAY),
        row(datetime(2026, 11, 22, 8, 30), datetime(2026, 11, 22, 8, 35), "东楼", "东楼二层女卫生间",
            "东楼二层女卫生间管道检修完成，已恢复供水",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 8, 45), datetime(2026, 11, 22, 8, 50), "西楼", "西楼一层大厅",
            "西楼一层大厅积水已清理完毕，现场已恢复",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 9, 0), datetime(2026, 11, 22, 9, 5), "北院", "北院澧污水井",
            "北院澧污水井市政排水已到场，泵房水位回落",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 9, 15), datetime(2026, 11, 22, 9, 20), "急诊", "急诊绿色通道",
            "急诊绿色通道照明已恢复，观察十分钟无闪烁",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 9, 30), datetime(2026, 11, 22, 9, 35), "体检中心", "体检中心二层采血室",
            "体检中心二层采血室叫号屏已更换，待厂商到场调试",
            "处置中", "否", DAY),
        row(datetime(2026, 11, 22, 9, 45), datetime(2026, 11, 22, 9, 50), "南楼", "南楼坳配电间",
            "南楼坳配电间空调已更换，机房温度回落",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 10, 0), datetime(2026, 11, 22, 10, 5), "住院部", "住院部电梯厅",
            "住院部电梯厅读卡器已更换，权限已重新下发",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 10, 15), datetime(2026, 11, 22, 10, 20), "南楼", "南楼二层护士站",
            "南楼二层护士站网络已恢复，交换机端口故障已更换",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 10, 30), datetime(2026, 11, 22, 10, 35), "地下车库", "西楼地下车库",
            "西楼地下车库道闸控制器已复位，自动抬杆恢复",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 10, 45), datetime(2026, 11, 22, 10, 50), "东楼", "东楼一层门诊大厅",
            "东楼一层门诊大厅导诊屏已更换，播放正常",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 11, 0), datetime(2026, 11, 22, 11, 5), "手术楼", "手术楼四层手术间3",
            "手术楼四层手术间3驱动电源已更换，试运行十分钟正常",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 11, 15), datetime(2026, 11, 22, 11, 20), "影像楼", "医学影像楼一层机房",
            "医学影像楼一层机房机柜受潮检查完成，已干燥处理，观察中",
            "处置中", "否", DAY),
        row(datetime(2026, 11, 22, 11, 30), datetime(2026, 11, 22, 11, 35), "住院部", "住院部六层护士站",
            "住院部六层护士站呼叫器已更换电池并测试通过",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 11, 45), datetime(2026, 11, 22, 11, 50), "后勤仓库", "后勤仓库垭口",
            "后勤仓库垭口锁芯已更换，开闭正常",
            "已恢复", "是", DAY),
        row(None, datetime(2026, 11, 22, 12, 0), "西楼", "西楼三层卫生间",
            "今早七点西楼三层卫生间再次渗水，地面有积水",
            "未闭环", "否", DAY),
        row(datetime(2026, 11, 22, 12, 20), datetime(2026, 11, 22, 12, 25), "门诊楼", "门诊楼一层分诊台",
            "门诊楼一层分诊台叫号机通讯中断，改人工登记",
            "处置中", "否", DAY),
        row(datetime(2026, 11, 22, 12, 40), datetime(2026, 11, 22, 12, 45), "后勤仓库", "后勤仓库垭口",
            "后勤仓库垭口锁芯已更换，开闭正常，现场无遗留",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 13, 0), datetime(2026, 11, 22, 13, 5), None, "后勤仓库垭口",
            "后勤仓库垭口锁芯已更换，开闭正常，现场无遗留",
            "已恢复", "是", DAY, merge_area=True),
        row(datetime(2026, 11, 22, 13, 30), datetime(2026, 11, 22, 13, 35), "东楼", "3F男卫",
            "3F男卫通水试验合格，供水正常，地面已擦干",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 14, 0), datetime(2026, 11, 22, 14, 5), "南楼", "南楼三层护士站",
            "南楼三层护士站空调滤网堵塞，已清洗",
            "已处置", "否", DAY),
        row(datetime(2026, 11, 22, 14, 30), datetime(2026, 11, 22, 14, 35), "门诊楼", "门诊楼一层分诊台",
            "门诊楼一层分诊台叫号机通讯已恢复",
            "已恢复", "是", DAY),
        row(datetime(2026, 11, 22, 15, 0), datetime(2026, 11, 22, 15, 5), "西楼", "西楼三层卫生间",
            "西楼三层卫生间已通水试验合格，地面干燥",
            "已恢复", "是", DAY),
    ]


def build_workbook(rows: list[dict]) -> Workbook:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "值班日志"

    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="DCE6F1")

    widths = [18, 18, 10, 24, 52, 14, 10, 18, 8]
    for idx, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(idx)].width = width

    # 第 1 行：标题（合并）
    sheet.cell(row=1, column=1, value=TITLE)
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)
    sheet.cell(row=1, column=1).font = Font(bold=True, size=14)
    sheet.cell(row=1, column=1).alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 26

    # 第 2 行：说明（合并）——班次锚点在这里
    sheet.cell(row=2, column=1, value=META)
    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=9)
    sheet.cell(row=2, column=1).alignment = Alignment(horizontal="left", vertical="center")

    # 第 3 行：分组表头
    for (start_col, end_col), label in zip(GROUP_SPANS, GROUP_HEADERS):
        sheet.cell(row=3, column=start_col, value=label)
        if end_col > start_col:
            sheet.merge_cells(start_row=3, start_column=start_col, end_row=3, end_column=end_col)
    for col in range(1, 10):
        cell = sheet.cell(row=3, column=col)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    # 第 4 行：子表头
    for col, label in enumerate(SUB_HEADERS, start=1):
        cell = sheet.cell(row=4, column=col, value=label)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    # 数据行
    excel_row = 5
    for item in rows:
        if item["blank"]:
            excel_row += 1  # 整行空：读表时应被跳过，不产生任何记录
            continue
        recorder = NIGHT_RECORDER if item["shift"] == NIGHT else DAY_RECORDER
        values = [
            item["t"],
            item["rt"],
            item["area"],
            item["fac"],
            item["ev"],
            item["st"],
            item["rf"],
            recorder,
            item["shift"],
        ]
        for col, value in enumerate(values, start=1):
            cell = sheet.cell(row=excel_row, column=col)
            if value is None:
                continue
            if item["raw_number"] and col == 1:
                # 序列号：不带日期格式，读出来是数字，取数层要自己换算
                cell.value = value
                cell.number_format = "General"
            else:
                cell.value = value
            cell.alignment = Alignment(vertical="top", wrap_text=(col == 5))
            cell.border = border
        excel_row += 1

    # 纵向合并：区域列 / 事件列（按「首行取值」还原）
    for index, item in enumerate(rows):
        if not (item["merge_area"] or item["merge_ev"]):
            continue
        anchor_row = 5 + index - 1
        target_row = 5 + index
        if item["merge_area"]:
            sheet.merge_cells(start_row=anchor_row, start_column=3, end_row=target_row, end_column=3)
        if item["merge_ev"]:
            sheet.merge_cells(start_row=anchor_row, start_column=5, end_row=target_row, end_column=5)

    sheet.freeze_panes = "A5"
    return workbook


def main() -> int:
    parser = argparse.ArgumentParser(description="生成值班日志样例 xlsx")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parents[1] / "tests" / "samples" / "duty_log_night.xlsx"),
        help="输出路径",
    )
    args = parser.parse_args()

    rows = build_rows()
    workbook = build_workbook(rows)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out_path)
    print(f"已生成 {out_path}（{len(rows)} 行数据，含 {sum(1 for r in rows if r['blank'])} 行空行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
