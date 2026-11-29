from uuid import UUID

from app.jobs.celery_app import celery_app


def enqueue_parse_job(*, workspace_id: UUID, job_id: UUID) -> None:
    celery_app.send_task(
        "knowledge.parse_document", kwargs={"workspace_id": str(workspace_id), "job_id": str(job_id)}, retry=False
    )

def enqueue_index_job(*, workspace_id: UUID, job_id: UUID) -> None:
    """数据库提交后，将索引任务发送到队列。"""
    celery_app.send_task(
        "knowledge.index_document",
        kwargs={"workspace_id": str(workspace_id), "job_id": str(job_id)},
        retry=False,
    )