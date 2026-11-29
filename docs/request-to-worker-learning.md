# 从登录请求到后台解析

这是 ProductDesk 的入门讲解。AI 生成图用于理解角色，具体实现以代码为准。

![登录安全、两种 Session 与后台任务](assets/request-to-worker.png)

图中 `running` 被生成成了 `runing`，正确代码拼写是 `running`。文件存储旁的 S3/OSS 是示例，本项目当前使用 backend/storage 本地目录。图中流程为简化图：Worker 协调解析、文件保存和数据库更新，并不是 MinerU 直接写我们的数据库。

## 1. Cookie、登录 Session 和数据库 Session

Cookie 是浏览器保存、按域名和路径等规则自动携带的小段数据。这里放随机登录凭证，不放数据库连接，也不直接放用户密码。

登录 Session 是服务端保存的登录状态。浏览器携带 Cookie 中的凭证，后端在 Redis 查会话，再检查数据库里的账号状态与会话版本，确认当前身份。退出登录会撤销会话。Cookie 是凭证的载体，Redis 会话是凭证对应的服务端状态。

项目还有登录前凭证：prelogin Cookie 绑定登录前的 CSRF、人机验证等流程；登录 Cookie 绑定已经登录的用户。登录前凭证不代表用户已登录。这是两种认证阶段，不是两种数据库 Session。

SQLAlchemy Session 是数据库操作会话，管理 ORM 对象与事务。一次 HTTP 请求可创建一个 Session；事务正常完成后 commit，异常时 rollback，最后关闭会话。数据库连接可被连接池复用，不必每个 Session 都新建物理连接。

SessionDep 是 Session 加上 Depends(get_db) 的类型别名。接口用它声明“请 FastAPI 创建并管理这个数据库会话”，函数实际拿到的仍是 Session 对象。服务、仓储由调用方传入 Session；不是“查询用 SessionDep，写入用 Session”。

## 2. CSRF 和 CORS 分别做什么

CSRF（跨站请求伪造）利用浏览器可能自动携带登录 Cookie 的特点，让用户在不知情时向目标网站提交操作。项目写请求会先验证登录，再检查来源及 X-CSRF-Token。前端统一请求工具取得 Token 并放入请求头；后端用服务端保存的值比较。Token 不是密码，也不是“用户亲自点击”的绝对证明。

Cookie 的 HttpOnly 限制 JavaScript 读取凭证；Secure 要求经 HTTPS 发送；SameSite 限制部分跨站携带场景。这些各有作用，不能把 HttpOnly 当作完整的 CSRF 防护。

CORS（跨源资源共享）规定浏览器脚本能否读取跨源响应，并可能通过预检决定是否继续发送实际请求。源由协议、主机、端口组成，所以 localhost:5173 和 localhost:8000 不同源。CORS 不是登录鉴权，服务器脚本不会因为浏览器 CORS 规则就被阻止调用 API；某些简单跨源请求即使读不到响应也可能已发送，不能拿 CORS 代替 CSRF 防护。

本机前端通过 Vite 将 /api 代理到后端，浏览器访问的是前端同源 /api 地址。直接跨源调用并携带 Cookie 时，还需正确配置客户端凭据与后端精确来源许可，不能只修改 CORS 就宣称已经安全。

参考：[MDN CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)、[MDN CSRF](https://developer.mozilla.org/en-US/docs/Web/Security/Attacks/CSRF)。

## 3. Job、消息、队列和 Worker

| 名称 | 在项目里的含义 | 主要保存在哪里 |
| --- | --- | --- |
| Job（作业/任务记录） | 记录任务身份、状态、轮次、进度和错误 | PostgreSQL 的 jobs 表 |
| 消息 | 告诉 Worker 执行哪个任务，携带任务名与编号 | 投递到消息队列 |
| 队列 | 消息等待被消费的通道 | Redis，由 Celery 管理 |
| Worker（执行进程） | 消费消息并运行解析业务 | 独立 Python 进程 |
| Redis | 键值服务，本项目用于认证状态和 Celery Broker 等 | Redis 服务，按配置与键命名隔离用途 |
| Celery | 负责消息投递、任务注册和 Worker 消费等机制 | Python 库与运行进程 |
| Beat | 定时投递维护消息，不直接执行扫描 | 独立调度进程 |
| 维护 Worker | 消费维护队列，检查并收尾超时任务 | 独立进程和队列 |

Job 是工作记录，消息是“去做这项工作”的通知，Worker 是执行者。它们不是同一个对象。队列中的消息也不是原始 PDF；原文件已经由存储层保存。

## 4. 上传 PDF 的完整顺序

1. 浏览器上传文件，自动携带匹配规则的 Cookie；请求工具为写操作附带 CSRF Token。
2. 后端验证身份、来源、CSRF、空间权限和文件限制。
3. 保存原文件，创建文档版本与 queued Job，提交数据库事务。失败时按已有规则清理本次文件。
4. 提交成功后发送 Celery 消息，消息携带任务名、空间编号和任务编号。发送失败保留 queued，现有补投脚本可处理，尚未自动调度排队补投。
5. Worker 消费消息，原子领取 queued Job，将其改成 running 并递增 attempt，同时将版本改为 parsing。
6. Worker 读取文件，调用 MinerU SDK 上传并查询结果。轮询期间以独立数据库 Session 更新心跳；上传下载的阻塞期间目前没有周期心跳。
7. 解析成功保存独立 JSON 产物，在同一数据库事务中完成 Job 并关联文档版本的解析产物；状态和 attempt 条件防止旧执行者覆盖结果。
8. 预览弹窗查询版本对应的 Job；queued/running 时每 3 秒再查，succeeded 后读取正文，failed 后显示失败。成功只表示解析完成，不表示已经建好向量索引或正式发布。

## 5. 心跳、超时和重试

心跳表示“当前轮次还在执行”，不是解析进度。Beat 默认每 60 秒投递扫描；维护 Worker 默认寻找 1800 秒无心跳任务。收尾 UPDATE 再次检查状态、轮次和心跳时间，任务与版本一起标记 failed；更新冲突则跳过或回滚。阈值不是强制终止云端请求的总时限。

管理员点击“重新解析”时，POST 请求仍检查 CSRF。失败任务重新 queued，版本回到 uploaded；此时 attempt 不增加。Worker 下一次真正领取时才加一。比如第 2 轮失败后重试，第 3 轮开始，旧 Worker 携带 attempt=2 的心跳或结果就会被拒绝。

前端隐藏按钮只是交互提示，最终管理员权限始终由后端检查。队列可能出现重复通知；项目依靠条件领取与执行轮次实现状态保护，不能声称消息绝对只送达一次。
