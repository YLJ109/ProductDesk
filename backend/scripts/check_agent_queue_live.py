"""真实 Beat→Redis→Worker→PostgreSQL 扫描验收，使用专属队列和隔离表。"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker


def child(mode, schema, queue, directory):
    """仅测试进程重定向业务会话到专属 schema，扫描实现不替换。"""
    from app.db.session import engine
    from app.jobs.celery_app import celery_app
    from app.modules.agent import tasks

    tasks.SessionLocal = sessionmaker(bind=engine.execution_options(schema_translate_map={None: schema}))
    celery_app.conf.update(
        imports=("app.modules.agent.tasks",),
        task_default_queue=queue,
        task_routes={"agent.expire_runs": {"queue": queue}},
        beat_schedule={
            "test-agent-expiry": {
                "task": "agent.expire_runs",
                "schedule": 1.0,
                "options": {"expires": 10, "queue": queue},
            }
        },
        worker_enable_remote_control=False,
    )
    if mode == "worker":
        celery_app.Worker(
            pool="solo",
            queues=[queue],
            concurrency=1,
            hostname=f"p7test@{os.getpid()}",
            without_gossip=True,
            without_mingle=True,
            without_heartbeat=True,
            loglevel="INFO",
        ).start()
    else:
        celery_app.Beat(
            schedule=str(Path(directory) / "schedule"), pidfile=str(Path(directory) / "beat.pid"), loglevel="INFO"
        ).run()


def main(*, restart=False):
    """只创建和清理本次随机命名空间、队列及子进程。"""
    from app.core.config import get_settings
    from app.db.session import engine
    from app.jobs.celery_app import celery_app

    if not get_settings().agent_expiry_enabled:
        raise SystemExit("AGENT_EXPIRY_ENABLED 已关闭；未执行真实队列验收。")
    marker = uuid4().hex
    schema, queue = "p7_queue_" + marker, "p7_queue_" + marker
    directory = Path("test-artifacts/p7-queue") / marker
    directory.mkdir(parents=True, exist_ok=True)
    processes, logs = [], []
    cid, rid = uuid4(), uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            connection.execute(text(f'CREATE TABLE "{schema}".conversations (id uuid PRIMARY KEY)'))
            connection.execute(
                text(f"""CREATE TABLE "{schema}".agent_runs (
                id uuid PRIMARY KEY, conversation_id uuid, status text, expires_at timestamptz,
                updated_at timestamptz, error_code text)""")
            )
            connection.execute(text(f'INSERT INTO "{schema}".conversations VALUES (:cid)'), {"cid": cid})
            connection.execute(
                text(f"""INSERT INTO "{schema}".agent_runs VALUES
                (:rid, :cid, 'waiting', now() - interval '1 minute', now(), NULL)"""),
                {"rid": rid, "cid": cid},
            )

        def start(mode, label=None):
            log = (directory / f"{label or mode}.log").open("w", encoding="utf-8")
            logs.append(log)
            command = [
                sys.executable,
                "-X",
                "utf8",
                "-m",
                "scripts.check_agent_queue_live",
                "--child",
                mode,
                "--schema",
                schema,
                "--queue",
                queue,
                "--directory",
                str(directory.resolve()),
            ]
            processes.append(
                subprocess.Popen(
                    command,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            )
            return processes[-1]

        worker = start("worker")
        beat = start("beat")
        deadline = monotonic() + 35
        while monotonic() < deadline:
            if any(process.poll() is not None for process in processes):
                raise RuntimeError(f"测试进程提前退出，查看 {directory}")
            with engine.connect() as connection:
                row = connection.execute(
                    text(f'SELECT status, error_code FROM "{schema}".agent_runs WHERE id=:id'), {"id": rid}
                ).one()
            if row.status == "expired" and row.error_code == "execution_expired":
                print("通过：真实 Beat 定时投递 → Redis 专属队列 → solo Worker → 原扫描函数 → PostgreSQL 过期终态。")
                break
            sleep(0.5)
        else:
            raise TimeoutError(f"35 秒内未完成，查看 {directory}")
        if restart:
            # 停掉自己创建的调度器和消费者，停机期间显式投递到同一专属队列。
            for process in (beat, worker):
                process.terminate()
                process.wait(timeout=10)
            with celery_app.connection_for_write() as connection:
                connection.channel().queue_purge(queue)
            second_id, protected_id = uuid4(), uuid4()
            with engine.begin() as connection:
                original = connection.execute(
                    text(f'SELECT updated_at FROM "{schema}".agent_runs WHERE id=:id'), {"id": rid}
                ).scalar_one()
                connection.execute(
                    text(f"""INSERT INTO "{schema}".agent_runs VALUES
                    (:id, :cid, 'running', now() - interval '1 minute', now(), NULL),
                    (:protected, :cid, 'completed', now() - interval '1 minute', now(), NULL)"""),
                    {"id": second_id, "protected": protected_id, "cid": cid},
                )
            celery_app.send_task("agent.expire_runs", queue=queue, ignore_result=True)
            with celery_app.connection_for_write() as connection:
                queued = connection.channel().queue_declare(queue=queue, passive=True).message_count
                assert queued >= 1, "停机时消息没有留在专属队列"
            with engine.connect() as connection:
                assert (
                    connection.execute(
                        text(f'SELECT status FROM "{schema}".agent_runs WHERE id=:id'), {"id": second_id}
                    ).scalar_one()
                    == "running"
                )
            replacement = start("worker", "worker-restarted")
            assert replacement.pid != worker.pid
            deadline = monotonic() + 35
            while monotonic() < deadline:
                if replacement.poll() is not None:
                    raise RuntimeError("重启后的测试 Worker 提前退出")
                with engine.connect() as connection:
                    row = connection.execute(
                        text(f'SELECT status, error_code FROM "{schema}".agent_runs WHERE id=:id'), {"id": second_id}
                    ).one()
                if row.status == "expired" and row.error_code == "execution_expired":
                    break
                sleep(0.3)
            else:
                raise TimeoutError("重启 Worker 未消费停机期间投递的任务")
            with engine.connect() as connection:
                assert (
                    connection.execute(
                        text(f'SELECT updated_at FROM "{schema}".agent_runs WHERE id=:id'), {"id": rid}
                    ).scalar_one()
                    == original
                )
                assert (
                    connection.execute(
                        text(f'SELECT status FROM "{schema}".agent_runs WHERE id=:id'), {"id": protected_id}
                    ).scalar_one()
                    == "completed"
                )
            (directory / "result.json").write_text(
                json.dumps(
                    {
                        "passed": True,
                        "worker_pids": [worker.pid, replacement.pid],
                        "queued_while_stopped": queued,
                        "terminal_preserved": True,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print("通过：Worker 停机期间消息留队，新的 Worker 消费并收尾；原过期记录与完成终态保持不变。")
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)
        for log in logs:
            log.close()
        with celery_app.connection_for_write() as connection:
            connection.channel().queue_delete(queue)
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        print("本次测试队列、隔离表和子进程已清理；未操作既有 Worker 或业务记录。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restart", action="store_true", help="额外验证专属 Worker 停机积压与重启消费")
    parser.add_argument("--child", choices=("worker", "beat"), help=argparse.SUPPRESS)
    parser.add_argument("--schema", help=argparse.SUPPRESS)
    parser.add_argument("--queue", help=argparse.SUPPRESS)
    parser.add_argument("--directory", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        child(args.child, args.schema, args.queue, args.directory)
    else:
        main(restart=args.restart)
