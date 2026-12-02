# 打印机售后中文资料集

本资料集让客服用中文查找排查方法、整理工单并交给技术支持。不是 Brother 官方客服系统，也不代表获得厂商授权。

## 数据范围

- 工作空间：打印机售后服务。
- 产品：Brother DCP-L2550DW，型号来自官方支持站，不虚构产品参数。
- 联网与安装：脱机排查、首次接入、换路由器、重复队列、远程协助，共 5 篇。
- 故障与耗材：碳粉不足、原稿卡纸、打印质量、卡纸分类、耗材咨询，共 5 篇。
- 售后受理规范：首次登记、技术交接、状态记录、回访结单、知识维护，共 5 篇。
- 三个演示工单分别覆盖网络变更、碳粉咨询和重复卡纸；演示人员与邀请沿用 example.com，不发送邮件。

## 来源与性质

3 篇为已核对的官方英文网页的简短中文摘要，包含原始链接、型号和地区，不是官方中文译本；12 篇为原创内部演示作业规范，不是假冒厂商政策。所有主要正文为中文。各篇均在开头标注性质，详细清单及内容摘要校验值见 manifest.json。

官方来源：

- [脱机或暂停](https://support.brother.com/g/b/faqend.aspx?c=us&faqid=faq00002646_007&lang=en&prod=dcpl2550dw_us)
- [碳粉不足](https://support.brother.com/g/b/faqend.aspx?c=us&faqid=faq00002214_004&lang=en&prod=dcpl2550dw_us)
- [原稿卡纸](https://support.brother.com/g/b/faqend.aspx?c=us&faqid=faq00000694_036&lang=en&prod=dcpl2550dw_us)

本资料不提供未经核对的保修年限、收费、时限、耗材型号、拆装步骤或安全策略变更。没有覆盖到的具体问题应补充官方资料后再回答。

## 操作与验证

在 backend 目录执行：

```powershell
uv run python -X utf8 -m scripts.prepare_printer_corpus
uv run python -X utf8 -m scripts.seed_enterprise_support seed --root fixtures/printer-support
uv run python -X utf8 -m scripts.seed_enterprise_support status --root fixtures/printer-support
uv run python -X utf8 -m scripts.check_printer_corpus
```

准备脚本生成确定的本地内容；导入脚本按名称避免重复创建，文档通过实际上传、解析、向量化和发布流程。自定义资料集禁止执行 retire-old；不会清理旧空间。修改已导入文档正文后应走版本更新流程，重复 seed 不会覆盖现有文件。

可试的问题：

1. 选“联网与安装”：Windows 11 打印机显示脱机，先检查什么？
2. 选“故障与耗材”：提示 Toner Low，但打印仍清楚，需要换硒鼓吗？
3. 选“售后受理规范”：客户反复卡纸，我创建售后工单前需要收集什么？

检索检查验证真实已发布资料及向量命中，不等于真实回答模型或人工确认建单已验收。

外部向量服务超时后，可执行 `uv run python -X utf8 -m scripts.finish_printer_import`，仅补跑本资料集排队或失败的索引，跳过正在运行的任务。它调用原索引流程及原子领取，不直接改为已发布；一次失败后会报错退出，不无限重试。补跑成功不代表外部服务超时根因已经解决。

只读页面验证：`uv run --offline --with playwright python -X utf8 -m scripts.check_printer_ui`；需要本机 Edge、开发服务及已有 Playwright 缓存。
