# GitHub 协作操作指南

本文档用于指导项目成员通过 GitHub 协同开发 `uav_tracking_experiment`。

项目仓库：<https://github.com/indexQWQ/uav_tracking_experiment>

## 1. 协作原则

1. GitHub 仓库是代码、配置、正式文档和任务变更记录的共同事实源。
2. 每位成员使用自己的 GitHub 账号、电脑目录和开发分支。
3. 不共享 GitHub 密码、验证码、访问令牌或 SSH 私钥。
4. 不直接在 `main` 上开发；每项任务使用独立分支并通过 Pull Request 合并。
5. 开始任务前阅读：
   - `AGENTS.md`
   - `README.md`
   - `docs/CURRENT_STATUS.md`
   - 当前任务相关的正式文档
6. 一项任务原则上只推进一个主要业务模块：
   - `common`
   - `person_search`
   - `traffic`
   - `mission`
   - `flight`

## 2. 仓库中包含与不包含的内容

仓库包含：

- `src/`：项目源代码
- `tests/`：单元测试和 Mock/Fake 测试
- `configs/`：实验和 Flight 配置
- `scripts/`：运行、评估与部署辅助脚本
- `docs/`：架构、状态、安全和 API 文档
- `models/`：当前项目使用的5个模型文件

仓库默认不包含：

- `data/input/`：本地数据集和输入视频
- `outputs/`：实验结果、评估输出和视频；仅保留 `.gitkeep`
- `tmp/`：临时文件
- Python 缓存和本地虚拟环境
- `.env` 等本地环境变量或秘密文件

同伴克隆仓库后，需要单独获取 `data/input/` 数据。数据文件不要直接提交到普通 Git 历史。

## 3. 仓库所有者邀请同伴

1. 打开项目 GitHub 页面。
2. 进入 `Settings`。
3. 选择 `Access` -> `Collaborators`。
4. 点击 `Add people`。
5. 输入同伴的 GitHub 用户名或邮箱。
6. 确认账号后发送邀请。
7. 同伴通过邮件或 GitHub 通知接受邀请。

个人账号下的私有仓库协作者拥有写入权限，因此只邀请可信任的成员。

## 4. 同伴首次克隆仓库

在 PowerShell 中执行：

```powershell
cd <准备存放项目的父目录>
git clone https://github.com/indexQWQ/uav_tracking_experiment.git
cd uav_tracking_experiment
```

首次访问私有仓库时，Git 可能要求通过浏览器登录 GitHub。同伴应使用自己的账号完成授权。

检查仓库状态：

```powershell
git status --short --branch
git log -1 --oneline
git remote -v
```

正常情况下，本地 `main` 应跟踪 `origin/main`，且工作区干净。

## 5. 配置 Git 身份

每位成员在自己的电脑上配置姓名和邮箱：

```powershell
git config --global user.name "你的 GitHub 用户名或姓名"
git config --global user.email "你的 GitHub 邮箱"
```

检查结果：

```powershell
git config --global user.name
git config --global user.email
```

## 6. 开始一项新任务

先同步 `main`：

```powershell
git switch main
git pull --ff-only origin main
```

然后创建任务分支：

```powershell
git switch -c <模块>/<简短任务名>
```

示例：

```powershell
git switch -c flight/f3-estimator-tests
git switch -c person_search/detector-diagnostics
git switch -c docs/update-current-status
```

推荐分支前缀：

| 前缀 | 用途 |
| --- | --- |
| `flight/` | FlightController、MAVLink、状态机和飞控测试 |
| `person_search/` | 人物检测、跟踪、ReID 和评估 |
| `traffic/` | 交通分析与统计 |
| `mission/` | Mission 决策逻辑 |
| `common/` | 真正跨业务的通用基础设施 |
| `docs/` | 纯文档修改 |
| `chore/` | 不改变业务行为的仓库维护 |

不要两个人在同一个任务分支上同时修改，也不要从过期的 `main` 创建分支。

## 7. 任务开始前的说明

在 Issue、聊天或任务记录中写清楚：

```text
任务所属模块：
负责人：
任务目标：
预计修改文件：
完成标准：
计划运行的测试：
当前阻塞：
是否涉及 Jetson：是 / 否
是否涉及真实飞控：是 / 否
是否涉及 ARM / Offboard / 运动 / 电机：是 / 否
```

如果需要同时修改 `person_search`、`traffic`、`mission`、`flight` 中两个或以上模块，必须在编码前说明跨模块修改的原因、依赖方向、涉及文件和回归验证方式。

## 8. 提交代码

修改完成后先检查：

```powershell
git status --short
git diff
```

只暂存当前任务相关文件：

```powershell
git add <文件1> <文件2>
```

再次检查暂存内容：

```powershell
git diff --cached
git status --short
```

创建提交：

```powershell
git commit -m "<模块>: <简要说明>"
```

示例：

```powershell
git commit -m "flight: validate estimator freshness gate"
git commit -m "person_search: document detector diagnostic result"
git commit -m "docs: update current project status"
```

提交信息应描述实际完成的修改，不要使用 `update`、`fix stuff` 等含义不明确的文字。

## 9. 推送任务分支

首次推送该分支：

```powershell
git push -u origin <分支名>
```

例如：

```powershell
git push -u origin flight/f3-estimator-tests
```

后续推送同一分支只需：

```powershell
git push
```

## 10. 创建 Pull Request

1. 打开项目 GitHub 页面。
2. 点击新分支对应的 `Compare & pull request`。
3. 确认：
   - Base 分支为 `main`
   - Compare 分支为任务分支
4. 标题使用“模块 + 修改目标”。
5. 在说明中填写：

```text
任务所属模块：

完成内容：
- ...

修改文件：
- ...

测试：
- 命令：
- 结果：

未验证内容：
- ...

是否影响其他 Pipeline：否 / 是（说明）

实机操作：
- 是否连接真实飞控：
- 是否 ARM / DISARM：
- 是否进入 Offboard：
- 是否发送运动命令：
- 是否驱动电机：
- 是否拆桨：
```

6. 指定另一位成员进行 Review。
7. Review 通过且测试证据充分后再合并。

## 11. 代码审查要求

审查者重点检查：

- 是否符合 `AGENTS.md` 和正式架构文档。
- 是否保持 Person、Traffic、Mission、Flight 的依赖隔离。
- 是否引入不必要的跨模块依赖。
- 是否把 `pymavlink` 变成 Person 或 Traffic 的强制依赖。
- 是否包含真实测试证据，而不是只写“测试通过”。
- 是否意外提交数据集、实验输出、密码、令牌或本地绝对路径。
- Flight 修改是否遵守实机授权与安全边界。

审查发现问题时，在 Pull Request 中提出修改，不要直接覆盖对方尚未完成的工作。

## 12. 合并后同步本地仓库

Pull Request 合并后，各成员执行：

```powershell
git switch main
git pull --ff-only origin main
```

确认工作区干净后，可以删除已经合并的本地分支：

```powershell
git branch -d <已合并分支名>
```

删除远程分支可在 GitHub 合并页面操作，或由分支负责人执行：

```powershell
git push origin --delete <已合并分支名>
```

删除分支前必须确认 Pull Request 已合并，不能用 `-D` 强制删除仍包含未合并工作的分支。

## 13. 遇到冲突时

不要使用以下命令清除未知修改：

```text
git reset --hard
git checkout -- .
```

先保存并检查自己的工作：

```powershell
git status
git diff
```

如果不知道冲突如何处理，暂停提交，将 `git status` 和冲突文件列表发给另一位成员共同确认。不要通过删除文件或覆盖整个目录解决冲突。

## 14. 数据、模型和实验输出协作

### 数据集

`data/input/` 不进入 GitHub 仓库。同伴应从双方约定的共享位置获取相同数据，并保持项目配置所需的目录结构。

### 模型

当前5个模型文件保存在 `models/` 并进入仓库。如果后续模型显著增大或频繁变化，应评估 Git LFS、GitHub Release 或独立对象存储，不要反复提交大型二进制文件。

### 实验输出

`outputs/` 默认不进入 Git。需要共享结果时，优先共享：

- 小型 JSON、CSV 或 Markdown 摘要
- 评估命令和配置
- 必要的日志片段
- 外部存储中的视频或大型结果链接

不要为了分享一个结果而提交整个 `outputs/`。

## 15. Codex 协作方式

每位成员可以在自己的仓库副本中建立独立 Codex 任务。推荐任务提示：

```text
开始任务前读取 AGENTS.md、README.md、docs/CURRENT_STATUS.md
以及当前任务相关的正式文档。

先报告任务所属模块、目标、预计修改文件、验证方式，
以及是否涉及 Jetson 或真实飞控。

未经明确授权，不连接真实飞控、不 ARM、不进入 Offboard、
不发送运动指令、不修改 PX4 参数。

完成后按 AGENTS.md 第 23 节报告，并明确列出未验证内容。
```

Codex 任务用于辅助分析和实现；GitHub Issue、提交、Pull Request 和项目文档才是两位成员共同认可的协作记录。

## 16. Flight 实机安全

GitHub 协作权限不等于实机操作授权。普通代码任务不能自动授权：

- 打开真实 UART/USB 飞控设备
- 连接真实 Pixhawk
- ARM / DISARM
- 进入 Offboard
- 起飞、降落或发送运动指令
- 修改 PX4 参数
- 驱动电机

真实飞控操作必须由当前任务明确授权，并遵守 `docs/SAFETY.md`、`docs/HARDWARE.md`、`docs/PX4_CONFIG.md` 和 `AGENTS.md`。

涉及实机时指定一名现场操作者。另一位成员可以审查步骤和记录结果，但不能把远程聊天消息视为绕过安全条件的授权。

## 17. 常用检查命令

```powershell
# 当前分支和工作区状态
git status --short --branch

# 查看远程仓库
git remote -v

# 查看最近提交
git log --oneline -5

# 查看未暂存修改
git diff

# 查看已经暂存的修改
git diff --cached

# 同步 main
git switch main
git pull --ff-only origin main

# 查看本地分支及跟踪关系
git branch -vv
```

## 18. 新成员验收清单

同伴开始开发前确认：

- [ ] 已接受 GitHub 协作者邀请
- [ ] 已使用自己的账号克隆私有仓库
- [ ] 已配置 Git 用户名和邮箱
- [ ] `git status` 显示工作区干净
- [ ] 已阅读 `AGENTS.md`
- [ ] 已阅读 `README.md` 和 `docs/CURRENT_STATUS.md`
- [ ] 已了解 `data/input/` 和 `outputs/` 不进入 Git
- [ ] 已从最新 `main` 创建独立任务分支
- [ ] 已明确任务所属模块、完成标准和测试方式
- [ ] 涉及 Flight 时已明确实机授权与安全边界

