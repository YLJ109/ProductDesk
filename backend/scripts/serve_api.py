"""统一启动器的稳定 API 入口；直接 app.main 仍可用于单独热重载开发。"""

import uvicorn


def main(port: int = 8000) -> None:
    """不创建重载监督进程，避免 Windows 控制台 Ctrl+C 事件传播。"""
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=port,
        reload=False,
        loop="asyncio:SelectorEventLoop",
        log_config=None,
        access_log=False,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
