"""生成用于 P5 验收的三种文件；PDF 需要 reportlab 和 pymupdf。"""

import json
from pathlib import Path

import fitz
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUTPUT = Path(__file__).resolve().parents[1] / "test-artifacts" / "p5-demo"

MARKDOWN = """# ProductDesk 文档入库指南

本文为 ProductDesk P5 功能验收资料，不包含真实客户信息。

## 上传与支持格式
进入工作空间，打开知识库，然后点击上传文档。演示流程支持 Markdown、TXT 和 PDF。
Markdown 与 TXT 直接读取文字；PDF 先通过 MinerU 转成 Markdown 正文，再进入切分流程。
上传成功只表示原文件已保存，不能据此判断文档已经能够参与问答。

## 什么时候可以问答
文档需要依次完成解析、父子切分、向量索引和发布。
父正文保存在 PostgreSQL，子片段写入 Milvus，并携带父片段编号。
只有状态为 published，且被文档 active_version_id 指定为当前生效版本的内容，才能参与检索。
解析预览成功但没有索引任务的旧文档，需要补建索引任务；无需重复调用 MinerU。

## 检索与来源
ProductDesk 将向量检索与 BM25 关键词检索结合，使用 RRF 合并结果。
先找到子片段，再根据父片段编号读取完整父正文。回答中的 [1]、[2] 对应参考资料编号。
参考资料列表表示提供给模型的上下文，不代表每一条事实都已经由人工确认。

## 验收步骤
上传测试文件后，等待索引任务 succeeded、版本 published、生效版本非空，然后提问。
如果显示没有相关资料，优先核对索引与发布状态，不要只反复更换问法。
"""

TEXT = """ProductDesk 演示设备常见问题
以下为虚构的 PD-AIR-01 空气净化器测试资料，仅用于知识库检索验收。

问题：PD-AIR-01 出现 E02 故障码怎么办？
答案：E02 表示滤网仓盖没有关紧。先断开电源，重新安装滤网并关紧仓盖，然后接通电源。
如果仓盖已经关紧但 E02 仍出现，请停止使用并联系售后。不要自行短接仓盖检测开关。

问题：PD-AIR-01 更换滤网后如何复位？
答案：装好新滤网并关闭仓盖，通电后长按滤网复位键 5 秒，直到滤网指示灯熄灭。
复位动作不会修复未关闭的仓盖；应先排除 E02，再执行滤网复位。

问题：PD-AIR-01 可以水洗滤芯吗？
答案：不可以水洗 HEPA 滤芯。可用干燥软刷清理预滤网上的浮尘；滤芯破损时应更换。

问题：PD-AIR-01 夜间噪声较大如何处理？
答案：选择睡眠模式，检查机器是否放在平整地面，并确认进出风口没有被遮挡。
以上仅为演示规则，不能用于真实设备维修。
"""


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "ProductDesk-文档入库指南.md").write_text(MARKDOWN, encoding="utf-8")
    (OUTPUT / "ProductDesk-设备常见问题.txt").write_text(TEXT, encoding="utf-8")
    pdfmetrics.registerFont(TTFont("Chinese", "C:/Windows/Fonts/simsun.ttc"))
    normal = ParagraphStyle("body", fontName="Chinese", fontSize=11, leading=19, spaceAfter=10)
    title = ParagraphStyle("title", parent=normal, fontSize=21, leading=30, alignment=TA_CENTER, spaceAfter=18)
    heading = ParagraphStyle("heading", parent=normal, fontSize=14, leading=22, textColor=colors.HexColor("#2459c4"))
    story = [Paragraph("ProductDesk 售后服务演示规则", title)]
    story.append(Paragraph("测试产品：PD-AIR-01 空气净化器。本文全部规则均为虚构演示数据，不是实际销售承诺。", normal))
    sections = [
        (
            "一、演示保修规则",
            "PD-AIR-01 整机演示保修期为 24 个月，自购买凭证所载日期起计算。滤芯属于耗材，不纳入整机免费保修。人为进水、擅自拆修造成的损坏，不适用本演示免费保修规则。",
        ),
        (
            "二、提交售后申请",
            "提交售后申请时，需要提供设备序列号、购买凭证、故障描述以及故障照片。演示客服会在 2 个工作日内首次回复。此时间是首次响应时间，不是承诺完成维修的时间。",
        ),
        (
            "三、寄修与备份",
            "寄修前断开电源，取出水箱等可能漏液的附件（如有），妥善包装，并保留寄件单号。售后人员确认故障后提供处理方案。演示规则不要求客户提供账号密码或验证码。",
        ),
        (
            "四、资料边界",
            "E02 故障处理和滤网复位步骤见同一知识库中的《ProductDesk 设备常见问题》。本文未规定退款到账天数、备用机政策或真实客服电话；资料没有说明的问题应回答信息不足。",
        ),
    ]
    for name, content in sections:
        story.extend([Paragraph(name, heading), Paragraph(content, normal), Spacer(1, 3 * mm)])
    rows = [
        [Paragraph(a, normal), Paragraph(b, normal)]
        for a, b in [
            ("项目", "演示规定"),
            ("整机保修", "24 个月"),
            ("首次响应", "2 个工作日"),
            ("耗材滤芯", "不纳入整机免费保修"),
        ]
    ]
    table = Table(rows, colWidths=[50 * mm, 110 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#edf3ff")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d7e0ef")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(table)
    path = OUTPUT / "ProductDesk-售后服务演示规则.pdf"
    SimpleDocTemplate(str(path), pagesize=(210 * mm, 297 * mm), topMargin=18 * mm, bottomMargin=18 * mm).build(story)
    with fitz.open(path) as pdf:
        extracted = "".join(page.get_text() for page in pdf)
        assert "24" in extracted and "售后" in extracted
        for index, page in enumerate(pdf):
            page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5)).save(OUTPUT / f"pdf-page-{index + 1}.png")
        print(f"PDF 已生成并提取校验：{len(pdf)} 页")
    cases = [
        {
            "file": "ProductDesk-文档入库指南.md",
            "question": "ProductDesk 文档什么时候才能参与问答？",
            "expected": ["published", "生效"],
        },
        {
            "file": "ProductDesk-设备常见问题.txt",
            "question": "PD-AIR-01 的 E02 是什么意思，应该怎么处理？",
            "expected": ["仓盖", "电源"],
        },
        {
            "file": "ProductDesk-售后服务演示规则.pdf",
            "question": "演示规则中 PD-AIR-01 整机保修多久，售后首次回复要多久？",
            "expected": ["24", "2"],
        },
    ]
    (OUTPUT / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"生成目录：{OUTPUT}")


if __name__ == "__main__":
    main()
