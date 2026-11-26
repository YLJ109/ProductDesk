from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings

from app.api.health import router as health_router
from app.api.router import api_router

settings = get_settings()

# 应用实例：后续路由、中间件和生命周期管理都会组装到这里。
# title 会显示在自动生成的接口文档中。
app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
)

# 安装 CORS 中间件；浏览器凭据请求使用明确来源，不使用通配符 *。
app.add_middleware(
    CORSMiddleware,

    # allow_origins：允许哪些前端来源跨域读取接口响应。
    allow_origins=settings.trusted_origins,

    # allow_credentials：允许跨域请求携带 Cookie 等凭据。
    # 后续登录凭证保存在 Cookie 中，因此设为 True。
    allow_credentials=True,

    # allow_methods：允许跨域使用哪些 HTTP 请求方法。
    # GET 查询，POST 提交，PUT 更新。
    allow_methods=["GET", "POST", "PUT", "DELETE"],

    # allow_headers：允许前端跨域发送哪些请求头。
    # Content-Type 用于声明请求正文格式，例如 application/json。
    allow_headers=["Content-Type", "X-CSRF-Token"],
)

# 健康检查保持独立，方便部署时配置探针。
app.include_router(health_router)

# 统一注册业务接口，具体模块不需要重复写 /api/v1。
app.include_router(api_router)
