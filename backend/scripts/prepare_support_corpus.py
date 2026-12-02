"""下载可再分发的官方手册正文，保留来源、许可、快照与内容散列。"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "enterprise-support"
CATALOG = [
    (
        "文件协作服务",
        "Nextcloud",
        "CC BY 3.0",
        "https://docs.nextcloud.com/server/31/",
        [
            (
                "用户操作",
                [
                    ("文件访问与管理", "user_manual/en/files/access_webgui.html"),
                    ("文件分享", "user_manual/en/files/sharing.html"),
                    ("删除文件恢复", "user_manual/en/files/deleted_file_management.html"),
                ],
            ),
            (
                "同步与客户端",
                [
                    ("桌面与移动同步", "user_manual/en/files/desktop_mobile_sync.html"),
                    ("WebDAV访问", "user_manual/en/files/access_webdav.html"),
                    ("版本控制", "user_manual/en/files/version_control.html"),
                ],
            ),
            (
                "运维与故障处理",
                [
                    ("备份", "admin_manual/maintenance/backup.html"),
                    ("恢复", "admin_manual/maintenance/restore.html"),
                    ("故障排查", "admin_manual/issues/general_troubleshooting.html"),
                ],
            ),
        ],
    ),
    (
        "文件同步服务",
        "Syncthing",
        "CC BY 4.0",
        "https://docs.syncthing.net/",
        [
            (
                "部署与入门",
                [
                    ("快速入门", "intro/getting-started.html"),
                    ("自动启动", "users/autostart.html"),
                    ("防火墙配置", "users/firewall.html"),
                ],
            ),
            (
                "同步策略",
                [
                    ("文件版本", "users/versioning.html"),
                    ("忽略文件", "users/ignoring.html"),
                    ("文件夹类型", "users/foldertypes.html"),
                ],
            ),
            (
                "原理与支持",
                [
                    ("常见问题", "users/faq.html"),
                    ("同步机制", "users/syncing.html"),
                    ("设备标识", "dev/device-ids.html"),
                ],
            ),
        ],
    ),
    (
        "消息平台服务",
        "RabbitMQ",
        "Apache-2.0 OR MPL-2.0",
        "https://www.rabbitmq.com/docs/4.1/",
        [
            ("连接与可靠投递", [("连接", "connections"), ("心跳", "heartbeats"), ("消费者确认与发布确认", "confirms")]),
            ("队列与消费", [("队列", "queues"), ("消费者", "consumers"), ("死信交换机", "dlx")]),
            ("运维与故障处理", [("内存与磁盘告警", "alarms"), ("监控", "monitoring"), ("日志", "logging")]),
        ],
    ),
]


def download(item):
    """只提取正文并记录来源；失败不造替代内容。"""
    space, product, license_name, base, kb, title, path = item
    url = base + path
    response = httpx.get(url, follow_redirects=True, timeout=60)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    body = soup.select_one("article .theme-doc-markdown, article[role=main], div[role=main], article")
    if body is None:
        raise RuntimeError(f"正文不存在：{url}")
    for node in body.select("script, style, nav, .headerlink, .breadcrumbs, .theme-doc-footer"):
        node.decompose()
    text = body.get_text("\n", strip=True)
    if len(text) < 800:
        raise RuntimeError(f"正文过短：{url}")
    directory = ROOT / space / kb
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"{product}-{title}.txt"
    content = f"{product} 官方手册：{title}\n来源：{response.url}\n许可：{license_name}\n快照时间：{datetime.now(UTC).isoformat()}\n说明：官方英文正文快照，仅移除网页导航；适用版本以来源路径为准。非本项目承诺的服务政策。\n\n{text}\n"
    (directory / filename).write_text(content, encoding="utf-8")
    return dict(
        workspace=space,
        product=product,
        knowledge_base=kb,
        title=title,
        url=str(response.url),
        license=license_name,
        file=str((directory / filename).relative_to(ROOT)),
        chars=len(text),
        sha256=sha256((directory / filename).read_bytes()).hexdigest(),
    )


def main():
    items = [
        (space, product, license_name, base, kb, title, path)
        for space, product, license_name, base, bases in CATALOG
        for kb, docs in bases
        for title, path in docs
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(download, items))
    (ROOT / "manifest.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已验证 {len(results)} 份官方正文，共 {sum(x['chars'] for x in results)} 字符")


if __name__ == "__main__":
    main()
