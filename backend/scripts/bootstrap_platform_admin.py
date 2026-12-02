"""显式初始化首个平台管理员；不读取邮箱猜测身份，不开放 HTTP 接口。"""

import argparse
from uuid import UUID

from app.db.session import SessionLocal
from app.modules.platform.service import bootstrap_admin


def main() -> None:
    """要求明确账号 UUID 和操作原因；仅调用受事务保护的初始化服务。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", type=UUID, required=True)
    parser.add_argument("--reason", required=True)
    args = parser.parse_args()
    try:
        with SessionLocal() as session:
            bootstrap_admin(session, args.user_id, args.reason)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print("首个平台管理员已初始化，审计记录已保存；请重新登录。")


if __name__ == "__main__":
    main()
