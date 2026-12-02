"""显式初始化官方检查点表；部署时单独执行，不放进每次请求。"""

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import dict_row


def main():
    from app.db.checkpoints import checkpoint_conninfo

    with Connection.connect(
        checkpoint_conninfo(), autocommit=True, row_factory=dict_row, prepare_threshold=0
    ) as connection:
        connection.execute("CREATE SCHEMA IF NOT EXISTS agent_checkpoints")
        PostgresSaver(connection).setup()
    print("通过：agent_checkpoints 命名空间及官方检查点表已初始化。")


if __name__ == "__main__":
    main()
