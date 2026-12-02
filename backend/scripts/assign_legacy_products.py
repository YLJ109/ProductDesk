"""旧产品一次性归属工具；默认只预览，--apply 才提交。"""

import argparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.products.models.product import Product
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    parser = argparse.ArgumentParser(description="预览或执行旧产品空间归属")
    parser.add_argument("--owner-id", required=True, type=UUID, help="明确指定所有者用户编号")
    parser.add_argument("--name", default="产品工作台", help="目标空间名称")
    parser.add_argument("--apply", action="store_true", help="创建空间并提交归属；默认只预览")
    args = parser.parse_args()
    name = args.name.strip()
    if not 1 <= len(name) <= 100:
        raise SystemExit("空间名称长度须为 1～100 个字符")

    with Session(engine) as session:
        with session.begin():
            owner = session.scalar(select(User).where(User.id == args.owner_id).with_for_update())
            if owner is None or owner.status != "active":
                raise SystemExit("指定所有者不存在或已禁用")

            spaces = session.scalars(
                select(Workspace).where(Workspace.owner_id == owner.id, Workspace.name == name)
            ).all()
            if len(spaces) > 1:
                raise SystemExit("存在多个同名空间，停止执行；请先明确目标空间")
            workspace = spaces[0] if spaces else None
            if workspace is not None:
                member = session.get(Membership, (workspace.id, owner.id))
                if (
                    workspace.status != "active"
                    or member is None
                    or member.role != "owner"
                    or member.status != "active"
                ):
                    raise SystemExit("现有空间或所有者成员状态不正确，停止执行")

            # 执行时锁定待迁移产品；只操作尚未分配空间的记录。
            statement = select(Product).where(Product.workspace_id.is_(None)).order_by(Product.id)
            if args.apply:
                statement = statement.with_for_update()
            products = session.scalars(statement).all()

            print("模式：", "执行" if args.apply else "只读预览")
            print("所有者：", owner.email, owner.id)
            print("目标空间：", name, workspace.id if workspace else "尚未创建")
            print("待归属产品数：", len(products))
            for product in products:
                print(product.id, product.sku, product.name)

            if not args.apply:
                print("未修改数据。核对后添加 --apply 执行；执行时停止其他产品写入。")
                return
            if not products:
                print("没有待归属产品，无需修改。")
                return

            if workspace is None:
                workspace = Workspace(name=name, owner_id=owner.id)
                session.add(workspace)
                session.flush()
                session.add(Membership(workspace_id=workspace.id, user_id=owner.id, role="owner", status="active"))
                session.flush()

            for product in products:
                product.workspace_id = workspace.id
                product.version += 1  # 使迁移前打开的编辑页面失效，避免旧版本写入。
            session.flush()
            assigned_id = workspace.id

        print(f"已提交：{len(products)} 个产品归入空间 {assigned_id}；没有删除产品。")


if __name__ == "__main__":
    main()
