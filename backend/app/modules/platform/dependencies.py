"""平台读取权限依赖，写事务内授权由服务再次校验。"""

from typing import Annotated

from fastapi import Depends, HTTPException

from app.common.web.dependencies import CurrentUserDep, SessionDep
from app.modules.auth.models.user import User
from app.modules.platform import repository


def require_platform_admin(current_user: CurrentUserDep, session: SessionDep) -> User:
    """复用登录检查，并重新读取数据库中的平台权限。"""
    with session.begin():
        user = repository.get_user(session, current_user.id)
        if user is None or user.status != "active" or not user.is_platform_admin:
            raise HTTPException(status_code=403, detail="需要平台管理员权限")
        return user


PlatformAdminDep = Annotated[User, Depends(require_platform_admin)]
