"""列表关键字匹配：参数绑定并按字面处理百分号和下划线。"""

from sqlalchemy import String, cast, or_, true


def text_filter(keyword: str, *columns):
    """在明确允许的字段中查找，不将输入作为SQL或通配符。"""
    value = keyword.strip()
    return or_(*(cast(column, String).icontains(value, autoescape=True) for column in columns)) if value else true()
