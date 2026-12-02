# 平台模块目录与职责

最新调整：用户要求遵循项目现有 Repository 分层。此前 queries 方案已被替换，不继续沿用。

```text
backend/app/
  api/router.py
  modules/platform/
    __init__.py
    router.py          # HTTP 参数与错误映射
    schemas.py         # 输入校验及响应字段白名单
    dependencies.py    # 登录后的平台权限检查
    service.py         # 业务规则、事务、响应组装
    repository.py      # SQL 查询、分页、加锁、审计保存；不提交事务
    models.py          # 审计表 ORM 模型
```

router -> service -> repository；读取权限 dependency 复用 repository 查询当前身份。写服务在同一事务内重新检查权限、修改账号并保存审计；repository 不调用 begin/commit，不依赖 FastAPI 或响应模型。保留小模块扁平文件形式，避免每层仅一个文件却增加多层目录。

已删除旧 app/api/platform.py 和 queries.py，所有调用使用新路径。HTTP 路径与响应契约保持不变。

当前范围：账号管理页面及启停接口已有验收；空间/任务只读接口已保存并通过离线检查，页面待接入；跨空间写管理及实时服务管理未实现；开发环境迁移、加载新代码和真实管理员使用链路未在目录重构中处理。


2026-12-02 更新：空间与运行任务只读页面已接入，共用 PlatformNavigation；浏览器模拟接口与桌面/手机布局验收通过。真实管理身份与运行后端联调仍待验收，详见 P8 最新进度。

2026-12-02 真实隔离浏览器联调补充：账号启停/审计/旧会话失效、空间软删除过滤和两类任务已通过；最小管理范围验收完成。登录表单、实时任务执行、跨租户空间写管理未纳入本轮证据。下一步 P8 第 4 步，复验命令见 p8-learning-progress.md 末尾。
