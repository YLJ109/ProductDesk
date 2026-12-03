"""在表单解析前限制实际请求体，防止超限文件先占满临时存储。"""

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class RequestBodyLimitMiddleware:
    """同时检查声明长度和实际分块长度，不信任 Content-Length。"""

    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        lengths = [value for key, value in scope.get("headers", []) if key.lower() == b"content-length"]
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit():
                await JSONResponse({"detail": "请求长度无效"}, status_code=400)(scope, receive, send)
                return
            if len(lengths[0]) > 20 or int(lengths[0]) > self.max_bytes:
                await self.reject(scope, receive, send)
                return
        received = 0
        exceeded = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    exceeded = True
                    raise HTTPException(413, "请求体超过大小限制")
            return message

        try:
            await self.app(scope, limited_receive, send)
        except HTTPException:
            # FastAPI 通常自行映射413；直接ASGI调用时保留相同响应。
            if not exceeded:
                raise
            await self.reject(scope, receive, send)

    async def reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        """拒绝时不继续读取请求体，也不回显请求内容。"""
        await JSONResponse({"detail": "请求体超过大小限制"}, status_code=413, headers={"Cache-Control": "no-store"})(
            scope, receive, send
        )
