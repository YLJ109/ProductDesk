class BusinessError(Exception):
    """业务异常基类，便于统一识别；不负责发送 HTTP 响应。"""
