# ProductDesk 测试

统一入口、分层、依赖、隔离要求与CI说明见[测试指南](../../docs/testing.md)。默认在backend目录执行`uv run pytest -q`；完整规范入口为`uv run python -X utf8 -m scripts.check_code_quality`。真实服务使用显式集成或演练入口，不自动收集scripts。
