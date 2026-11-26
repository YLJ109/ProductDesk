from uuid import UUID
from redis import Redis
from sqlalchemy.orm import Session

from app.repositories import password_setup as setup_repository
from app.repositories import user as user_repository
from app.services.passwords import hash_password, is_password_valid

# 设置密码凭证无效、过期或已经使用。
class PasswordSetupTicketError(Exception):
    pass


# 账号当前状态不允许首次设置密码。
class PasswordSetupNotAllowedError(Exception):
    pass

# 完成首次设置密码，成功后返回用户 ID。
def complete_password_setup(session:Session,client:Redis,ticket:str,password:str) ->UUID:
    if not is_password_valid(password):
        raise ValueError("密码须为 8~20位,且至少包含英文字母或英文符号")

    user_id = setup_repository.consume_setup_ticket(client,ticket)

    if user_id is None:
        raise PasswordSetupTicketError("设置密码凭证已失效,请重新验证邮箱")

    password_hash = hash_password(password)

    with session.begin():
        updated_id = user_repository.set_initial_password(session,user_id,password_hash)

        if updated_id is None:
            raise PasswordSetupNotAllowedError("账号当前状态不允许首次设置密码，请重新登录")

    # 离开事务且提交成功后，才返回用户 ID。
    return updated_id