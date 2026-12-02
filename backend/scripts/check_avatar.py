"""头像图片校验与真实 PostgreSQL 回滚验证，不修改现有用户。"""

import base64
from io import BytesIO
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.responses import Response

from app.db.session import engine
from app.modules.auth.api.session import remove_avatar, update_avatar
from app.modules.auth.models.user import User
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.auth.services.avatar import MAX_AVATAR_BYTES, normalize_avatar


def main():
    output = BytesIO()
    Image.new("RGB", (600, 400), "blue").save(output, "PNG")
    data = output.getvalue()
    encoded = normalize_avatar(data)
    with Image.open(BytesIO(base64.b64decode(encoded.split(",", 1)[1]))) as image:
        assert image.size == (256, 256) and image.format == "JPEG"
    for bad in (b"<svg onload='alert(1)'/>", b"x" * (MAX_AVATAR_BYTES + 1), b"", data[:20]):
        try:
            normalize_avatar(bad)
            raise AssertionError("invalid image accepted")
        except HTTPException as error:
            assert error.status_code == 400
    print("通过：尺寸归一化、格式校验、空文件、损坏文件和超限拒绝")
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                uid, other = uuid4(), uuid4()
                with session.begin():
                    session.add_all(
                        [
                            User(id=uid, email=f"avatar-{uid}@example.com"),
                            User(id=other, email=f"avatar-{other}@example.com"),
                        ]
                    )
                identity = CurrentUserResponse(id=uid, email=f"avatar-{uid}@example.com")
                result = update_avatar(
                    session, identity, UploadFile(file=BytesIO(data), filename="test.png"), Response()
                )
                assert result.avatar_url == encoded
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                with session.begin():
                    assert session.get(User, uid).avatar_url == encoded
                    assert session.get(User, other).avatar_url is None
                result = remove_avatar(session, identity, Response())
                assert result.avatar_url is None
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                assert session.get(User, uid).avatar_url is None
            print("通过：真实数据库写入、独立会话读回、移除持久化及其他账户不受影响")
        finally:
            transaction.rollback()
    print("测试事务已回滚，没有保留测试用户")


if __name__ == "__main__":
    main()
