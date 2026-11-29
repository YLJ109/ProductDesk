from uuid import UUID

from app.jobs.celery_app import celery_app


def enqueue_parse_job(*, workspace_id: UUID, job_id: UUID) -> None:
    celery_app.send_task(
        "knowledge.parse_document", kwargs={"workspace_id": str(workspace_id), "job_id": str(job_id)}, retry=False
    )
