"""停写备份与空目标恢复；不自动停止服务、不删除已有数据。"""

import argparse
import hashlib
import json
import subprocess
import tarfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
WRITERS = {"api", "worker", "maintenance", "beat", "migrate"}


class Deployment:
    """命令参数列表传递，不拼接用户输入到 shell。"""

    def __init__(self, project, compose_file, env_file=None, file_service="api"):
        self.project = project
        self.file_service = file_service
        self.command = ["docker", "compose", "-p", project, "-f", str(Path(compose_file).resolve())]
        if env_file:
            self.command += ["--env-file", str(Path(env_file).resolve())]

    def run(self, *args, stdin=None, stdout=None):
        """备份内容直接流入文件，错误只报告阶段，避免打印连接信息。"""
        result = subprocess.run(
            self.command + list(args),
            cwd=ROOT,
            **({"input": stdin} if isinstance(stdin, bytes) else {"stdin": stdin}),
            stdout=stdout if stdout is not None else subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=600,
        )
        if result.returncode:
            raise RuntimeError(f"Compose {args[0]} 失败（{result.returncode}），请本机检查服务日志")
        return result.stdout

    def require_quiet(self):
        """主机外写入者由维护窗口隔离，已知应用写入者必须全部停止。"""
        running = set(self.run("ps", "--status", "running", "--services").decode().split())
        if running & WRITERS:
            raise ValueError("必须先停写 api/worker/maintenance/beat/migrate，再执行备份或恢复")
        if "postgres" not in running:
            raise ValueError("PostgreSQL 必须运行")

    def sql(self, statement):
        """SQL 仅为本模块固定查询；连接参数在容器内读取。"""
        return (
            self.run(
                "exec",
                "-T",
                "postgres",
                "sh",
                "-ec",
                'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "$1"',
                "psql",
                statement,
            )
            .decode()
            .strip()
        )

    def files(self, *args, stdin=None, stdout=None):
        """一次性只运行文件工具，不启动 API 或依赖。"""
        return self.run(
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--entrypoint",
            "tar",
            self.file_service,
            *args,
            stdin=stdin,
            stdout=stdout,
        )


def digest(path):
    """流式校验，避免大备份全部读入内存。"""
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def validate_archive(path):
    """拒绝路径穿越、符号链接和设备节点；恢复只接受普通文件与目录。"""
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts or not (member.isfile() or member.isdir()):
                raise ValueError("文件备份包含不安全成员")


def backup(deployment, directory):
    """独立新目录保存，只有全部成功后才写 manifest，半成品不能恢复。"""
    deployment.require_quiet()
    directory.mkdir(parents=True, exist_ok=False)
    started = datetime.now(UTC)
    revision = deployment.sql("SELECT version_num FROM alembic_version ORDER BY version_num")
    with (directory / "database.dump").open("wb") as output:
        deployment.run(
            "exec",
            "-T",
            "postgres",
            "sh",
            "-ec",
            'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc',
            stdout=output,
        )
    with (directory / "files.tar.gz").open("wb") as output:
        deployment.files("-czf", "-", "-C", "/data/storage", ".", stdout=output)
    validate_archive(directory / "files.tar.gz")
    manifest = {
        "format": 1,
        "source_project": deployment.project,
        "started_at": started.isoformat(),
        "completed_at": datetime.now(UTC).isoformat(),
        "revision": revision,
        "postgres_version": deployment.sql("SHOW server_version"),
        "files": {name: digest(directory / name) for name in ("database.dump", "files.tar.gz")},
        "vector_strategy": "rebuild_children_from_restored_parents",
        "secrets": "separate escrow required: encryption key, external credentials, runtime profile",
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def restore(deployment, directory):
    """验证备份后只向无业务表、无文件的新目标恢复；不提供覆盖开关。"""
    deployment.require_quiet()
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != 1 or set(manifest.get("files", {})) != {"database.dump", "files.tar.gz"}:
        raise ValueError("不支持的备份格式")
    if deployment.project == manifest["source_project"]:
        raise ValueError("恢复目标必须是不同的 Compose 项目")
    for name, expected in manifest["files"].items():
        if digest(directory / name) != expected:
            raise ValueError("备份校验和不一致")
    validate_archive(directory / "files.tar.gz")
    count = deployment.sql(
        "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
        "AND n.nspname NOT LIKE 'pg_toast%' AND c.relkind IN ('r','p','S','v','m','f')"
    )
    if count != "0":
        raise ValueError("恢复数据库不是空库，拒绝覆盖")
    listed = deployment.run(
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "--entrypoint",
        "find",
        deployment.file_service,
        "/data/storage",
        "-mindepth",
        "1",
        "-print",
        "-quit",
    )
    if listed.strip():
        raise ValueError("恢复文件卷非空，拒绝覆盖")
    with (directory / "database.dump").open("rb") as source:
        deployment.run(
            "exec",
            "-T",
            "postgres",
            "sh",
            "-ec",
            "exec pg_restore --exit-on-error --single-transaction --no-owner --no-acl "
            '-U "$POSTGRES_USER" -d "$POSTGRES_DB"',
            stdin=source,
        )
    with (directory / "files.tar.gz").open("rb") as source:
        deployment.files("-xzf", "-", "--no-same-owner", "-C", "/data/storage", stdin=source)
    if deployment.sql("SELECT version_num FROM alembic_version ORDER BY version_num") != manifest["revision"]:
        raise RuntimeError("恢复迁移版本不匹配")
    return manifest


def main():
    """显式选择部署和目录，不隐含操作当前开发环境。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("--project", required=True)
    parser.add_argument("--compose", type=Path, required=True)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    deployment = Deployment(args.project, args.compose, args.env_file)
    result = (backup if args.action == "backup" else restore)(deployment, args.directory.resolve())
    print(json.dumps({"action": args.action, "revision": result["revision"], "status": "completed"}))


if __name__ == "__main__":
    main()
