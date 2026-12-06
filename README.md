# 文渊阁 (wenyuange) — Antigravity 的飞书手机遥控器

AGY 在电脑上跑着长任务，人要出门或离开工位？  
**文渊阁**把你电脑上已经开着的 **Antigravity (AGY)** 原窗口接到免费个人版飞书：对话跑完主动推卡片到手机，左滑回复直接续进电脑上**同一个原窗口**（窗口忙时自动按序排队，归档自动开新窗）；回复里的命令和话术自动拆成卡片下方一条独立纯文本气泡，手机长按整条复制。走飞书官方出站长连接，切 4G/Wi-Fi 不掉线，不开公网端口（支持 macOS & Windows，零第三方 Python 依赖）。

> **免责与定位说明**：本项目为非官方个人开源工具，与 Google / Antigravity 及飞书官方无隶属关系。飞书卡片交互形式受开源项目 [`KKKKhazix/agent-autoloop`](https://github.com/KKKKhazix/agent-autoloop) 启发；不同于侧重后台定时/事件编排的无头调度中台，本工具专注**接管你电脑前台已开着的 AGY 桌面对话**。

### 它是什么 / 它不是什么
- **它是**：Antigravity 的飞书版稳定手机 Remote（解决离开工位后切网静默断连、完工干等、手机小屏难选字复制的问题）。
- **它不是**：不是 ToDesk 这类远程传画面工具，不是无头定时任务中台；**v1.0 暂不支持远程点击电脑端的权限确认弹窗**（若运行中弹出桌面授权框仍需回电脑处理）。

### 安全与数据边界（安装前先看）
- **本人白名单硬拦截**：仅响应 `config/config.json` 中配置的唯一本人 `owner_open_id` 一对一私聊，默认拒收群聊与任何其他发送者。
- **出站范围可控**：非私密目录的对话摘要会通过你自己的飞书机器人发往手机；写入 `private_paths` 的本地私密目录默认只推「已完成」固定状态模板，正文不出本机。
- **零公网暴露与包装器边界**：基于 `@larksuite/cli@1.0.100`（`2026-12-06` 实测）官方出站 WebSocket 长连接，本机不开放任何公网端口，飞书凭证仅留本地；`bin/feishu-send.mjs` 防受管路径误发，不防同账号恶意 shell 进程绕过。

---

## 一、零摩擦一键部署（直接把链接扔给你的 AI）

不用手动敲命令，也不用翻长教程。打开本机的 **Antigravity (AGY)**、**Claude Code** 或 **Codex**，直接发一句话即可：

```text
请克隆 https://github.com/KKfor26/wenyuange 并按 README.md 里的 AI 自动部署清单帮我完成体检、安装与飞书配置引导。
```

### 给 AI 的自动部署执行清单（AI Agent Auto-Install Spec）

> 当用户要求你部署本仓库时，严格按以下 4 步执行；**严禁向用户索要 `App Secret`，也不要读取用户其他项目的敏感文件**：
> 1. **只读体检**：检查 Python `>=3.10`（macOS 用 `python3`，Windows 用 `py -3`）、Node.js `>=20`、Git，以及本机 Antigravity 客户端是否在线；缺失则先告知用户。
> 2. **克隆与隔离安装**：将仓库克隆到 `~/wenyuange`（若尚未克隆），在 `./tools/feishu-cli` 局部安装锁定版本 `@larksuite/cli@1.0.100`（严禁污染全局 npm/pnpm）。
> 3. **安全引导飞书配置（零触碰密钥）**：向用户展示下方第二节的批量权限 JSON，引导其在 `open.feishu.cn` 建个人免费机器人并先发布基础版；让用户在**本地交互终端**自行运行 `lark-cli --profile wenyuange config init` 输入凭证；接着运行 `whoami` 保持长连接在线，提示用户回飞书控制台保存「使用长连接接收事件」+ `im.message.receive_v1` 并再次发布；用户手机给机器人发一句话后，将自动识别出的 `owner_open_id` 写入 `config/config.json`（必填，不可跳过）。
> 4. **验证与单卡闭环**：执行单元测试与 `doctor` 确认全部绿灯，启动 `serve`，并用当前会话发 1 张带 `<copy_block>` 的测试卡，等用户在手机飞书左滑回「收到」完成端到端验收。

---

## 二、飞书开放平台 2 分钟配机器人（注意先后顺序）

> **关键避坑**：飞书控制台保存「使用长连接接收事件」时，要求本机**已有一个客户端连上**，按下面顺序一次过：

1. 登录 [飞书开放平台](https://open.feishu.cn/app)（免费个人版即可）→ **创建企业自建应用** → 添加 **机器人** 能力。
2. **权限管理 → 批量导入权限**，粘贴最小权限集：
```json
{
  "scopes": {
    "tenant": ["im:message", "im:message:readonly", "im:message.p2p_msg:readonly", "im:message:send_as_bot"],
    "user": []
  }
}
```
3. 记下 `App ID` / `App Secret`，去 **版本管理与发布** 确认可用范围含本人，先发布一版基础版本。
4. 在本机执行第三节前两步并跑起 `whoami`（连上长连接）→ 回到飞书控制台 **事件与回调** 选 **「使用长连接接收事件」** 保存、添加 `im.message.receive_v1` → **再次发布版本**。手机给机器人发句「你好」，终端即刻打印你的 `owner_open_id`。

---

## 三、手动 4 步上手（macOS / Windows）

```bash
# 1. 克隆并局部安装 @larksuite/cli@1.0.100（Windows PowerShell 改用 mkdir tools\feishu-cli）
git clone https://github.com/KKfor26/wenyuange.git && cd wenyuange
mkdir -p tools/feishu-cli && npm --prefix tools/feishu-cli install @larksuite/cli@1.0.100

# 2. 交互式填凭证 + 保持长连接并识别本人 owner_open_id（Windows 用 lark-cli.exe 与 py -3）
./tools/feishu-cli/node_modules/@larksuite/cli/bin/lark-cli --profile wenyuange config init
python3 src/wenyuange.py whoami

# 3. 复制配置模板并填入 owner_open_id 与不想外发的 private_paths
cp config/config.example.json config/config.json

# 4. 单测、体检与启动
python3 -m unittest discover -s tests -v
python3 src/wenyuange.py doctor
python3 src/wenyuange.py serve
```

> **常驻建议**：macOS 用 `LaunchAgent` 托管 `serve`（防关桌面客户端时连带退出）；Windows 用 `pythonw.exe` 放进 `shell:startup` 或任务计划程序，`serve` 内置断线指数退避重连。

---

## 四、日常用法速查

| 手机飞书操作 | 效果 |
| :--- | :--- |
| **左滑引用任意卡片或短气泡** + 回复 | 活跃 AGY 窗口空闲直接唤醒，忙时严序 FIFO 排队、跑完自动释放；已归档会话自动新建置顶续接窗（卡片注明为摘要续接） |
| **长按卡片下方独立纯文本气泡** | 一键整条复制（由桌面输出中独立行 `<copy_block>...</copy_block>` 自动拆出） |
| `#桌面`（或 `#sessions`） | 实时列出电脑端活跃的顶层 AGY 会话清单；引用回 `1 你的指令` 或 `#续接 1 ...` 精准接回 |

**桌面会话主动推卡（自动锁定本人收件人与白名单防误发门禁）：**
```bash
node bin/feishu-send.mjs im +messages-send --as bot --msg-type interactive --content -
```

---

## 五、工作原理、实验性扩展与延伸阅读

```mermaid
flowchart LR
    Phone["手机飞书\n(左滑回复 / 长按短气泡)"] <-->|官方出站 WebSocket| Bus["wenyuange.py\n(本人白名单 + FIFO 队列)"]
    Bus <-->|SQLite WAL\nNOT NULL + CHECK| DB[("data/bridge_state.db")]
    Bus <-->|localhost Connect-RPC| AGY["桌面 Antigravity 原窗口"]
    AGY -->|bin/feishu-send.mjs| Phone
```

- **实验性扩展（默认关闭）**：`config/config.json` 中预留了 `#codex` / `#claude` 本地 CLI 开关，目前仅为单轮调用 + 拼接前文摘要，**深度远不如原生 AGY 窗口续聊**，按需开启即可。
- **延伸阅读（已收录 `docs/`）**：
  - [一次本地网关重构与两轮异构评审实录](docs/engineering-retrospective.md)
  - [高可靠 AI 工程闭环 SOP 与异构独立评审筛刺手册](docs/high-reliability-ai-sop.md)

MIT License
