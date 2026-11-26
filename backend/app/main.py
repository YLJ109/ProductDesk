from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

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
origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

# 【新增】将 CORS 中间件安装到应用。
app.add_middleware(
    CORSMiddleware,

    # allow_origins：允许哪些前端来源跨域读取接口响应。
    allow_origins=origins,

    # allow_credentials：允许跨域请求携带 Cookie 等凭据。
    # 后续登录凭证保存在 Cookie 中，因此设为 True。
    allow_credentials=True,

    # allow_methods：允许跨域使用哪些 HTTP 请求方法。
    # GET 查询，POST 提交，PUT 更新。
    allow_methods=["GET", "POST", "PUT"],

    # allow_headers：允许前端跨域发送哪些请求头。
    # Content-Type 用于声明请求正文格式，例如 application/json。
    allow_headers=["Content-Type"],
)

# 健康检查保持独立，方便部署时配置探针。
app.include_router(health_router)

# 统一注册业务接口，具体模块不需要重复写 /api/v1。
app.include_router(api_router)
