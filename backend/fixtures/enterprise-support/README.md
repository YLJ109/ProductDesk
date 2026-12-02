# 企业软件支持资料集

本集用于产品服务工作台的真实检索学习场景，不代表产品厂商授权的商业支持中心。

- 文件协作服务：Nextcloud 31，用户操作 / 同步与客户端 / 运维与故障处理。
- 文件同步服务：Syncthing 官方快照，部署与入门 / 同步策略 / 原理与支持。
- 消息平台服务：RabbitMQ 4.1，连接与可靠投递 / 队列与消费 / 运维与故障处理。

共 27 份官方正文，每库 3 份、约 32.5 万字符。中文名称方便查找，正文保留官方英文，不伪造翻译或服务承诺。manifest.json 记录来源 URL、许可、长度及 SHA-256；正文含抓取时间。只抽取 HTML 正文、移除导航，未宣称为最新产品版本。

## 来源、作者与许可

- Nextcloud 及文档贡献者；CC BY 3.0：https://docs.nextcloud.com/ ，许可 https://creativecommons.org/licenses/by/3.0/ 。快照为 server/31。
- Syncthing 贡献者；CC BY 4.0：https://github.com/syncthing/docs ，许可 https://creativecommons.org/licenses/by/4.0/ 。正文保留 docs.syncthing.net 来源。
- RabbitMQ 文档，Copyright Broadcom 及贡献者；采用 Apache-2.0：https://github.com/rabbitmq/rabbitmq-website 。仅使用 docs/4.1 文档，未收录博客。许可与 NOTICE 随资料保存。

## 演示业务边界

3 名 demo- 开头、example.com 域名的成员没有设置密码；6 份邀请用于待邀请展示，没有发送邮件或公开接受令牌。9 张工单标记【演示】，包含具体症状、待收集信息和排查方向，见 scenarios.json；不表示真实客户、实际故障或已完成修复。

## 复现

backend 目录下，`uv run --with beautifulsoup4 python -X utf8 -m scripts.prepare_support_corpus` 下载；`uv run python -X utf8 -m scripts.seed_enterprise_support seed` 向授权目标账号幂等导入。seed 创建演示数据并调用真实上传、队列及向量化，并非只读测试。旧空间替换仅限脚本两个明确 ID，且要求新资料全部发布，不是通用清库工具。
