# 云端同步范围

同一账号换电脑时，云端要能保存并同步本地桌面能展示的业务数据。Melina 按账号保存最新一份数据包，家里的后端接走之后，这份仍留在云端。

## 本地桌面能展示、应进入账号数据包的数据

这些目录在 local 的数据根下。开发仓库默认是 `local/data/`。用户另选位置时，以所选数据包为准。云端后端自己的目录是 `net_backend/data/`，账号数据包仍由 Melina 的 `data/sync/` 保存。

| 本地能展示的内容 | 数据位置 |
|---|---|
| 个人系统 | `personal/` |
| 工作系统、任务 | `task_mgmt/` |
| 知识库 | `knowledge/` |
| 文档 | `scratchpad/` |
| 笔记本 | `notebook/` |
| 备忘录 | `memo/` |
| 预算开支 | `stock/` |
| 大模型对话、角色、系统角色 | `agent/` |
| 英语学习工作区、词书进度 | `english_learning/` |
| 英语媒体 | `english_learning_media/` |
| 洞察天下的本地副本和订阅 | `news/` |
| PPT | `ppt_studio/` |
| 代码训练营 | `code_camp/` |
| 简历 | `resume/` |
| 狗子监控的配置和记录 | `dog_watch/` |
| 数字人 | `digital_human/` |
| 网页 Agent 的非会话数据 | `web_agent/` 中除 `sessions/` 以外的文件 |
| 智能爬虫题库 | `smart_crawler/` |
| 应用清单和布局 | `_meta/`、`_media/` |
| 本地用户表 | `users/` |

指纹同步会带上数据根里的其余文件，上面这些是桌面正在展示的种类。

## 不进数据包

| 内容 | 原因 |
|---|---|
| `models/faster-whisper/` | 语音识别权重，体积大，可重新下载 |
| `web_agent/sessions/` | 浏览器登录现场，不能拿到另一台电脑直接用 |
| 任意 `backups/` | 本机备份 |
| `_sync/` | 同步自己的状态 |

## Melina 另外单独保存的数据

这些不靠整包上传，手机和电脑会直接读写：

| 内容 | 位置 |
|---|---|
| 账号、会话、开通状态 | `data/melina.db` |
| 安装包 | `data/releases/` |
| 英语过滤进度 | `data/english-progress/{账号}.json` |
| 手机新闻快照 | `data/news/snapshot.json` |
| 账号数据包 | `data/sync/{账号}/` |

## 当前还缺的同步

- 桌面仍要手动上传、下载数据包。本地改完一条任务或一篇文档后，不会自动写到云端。
- 英语进度已经即时写到 Melina。英语工作区改完后，桌面把全文 `PUT /api/english-learning-workspace` 交给 Melina，由 Melina 经隧道转到云端后端 `net_backend` 落盘。Melina 不是这份全文的最终存放处。手机读全文仍走同一条隧道。
- 新闻快照由云端后端抓好后推到 Melina，写成 `data/news/snapshot.json`。启动时若观察库里已有数据，也会推一次。
- 手机目前只读英语、新闻和管家，不展示任务、预算、文档这些桌面数据。这些数据仍应留在账号数据包里，供其他电脑使用。
- 模型权重和浏览器会话按上表排除，换电脑后要重新准备。
