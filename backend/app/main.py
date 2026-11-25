from fastapi import FastAPI
from app.config import get_settings

settings = get_settings()

# 应用实例：后续路由、中间件和生命周期管理都会组装到这里。
# title 会显示在自动生成的接口文档中。
app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
)


@app.get("/health")
def health_check() -> dict[str, str]:
    # 当前只检查应用是否能响应请求。
    # 后续接入数据库后，再区分应用存活与依赖是否就绪。
    return {"status": "ok"}