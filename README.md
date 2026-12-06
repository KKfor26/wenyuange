# feishu-agy-bridge

用**免费个人版飞书（Lark）自建机器人**无缝遥控你电脑上的 **Google Antigravity (AGY)** 桌面会话：手机左滑引用卡片直接续聊原窗口、忙态严格按先后顺序排队、归档会话自动建新窗、`<copy_block>` 自动拆出免选字纯文本短气泡，以及本地私密目录不出站防误发门禁。

- **无需公网 IP、无需域名、无需内网穿透**：基于飞书官方命令行工具 `@larksuite/cli` 的出站长连接（WebSocket）。
- **轻量跨平台**：零第三方 Python 依赖（仅 Python 3.10+ 标准库 + Node.js 20+）。macOS 已实机长期验证；Windows 兼容逻辑已适配原生 `lark-cli.exe`、UTF-8 编码与 Win32 进程映像校验（建议优先在 PowerShell 7+ / `py -3` 下使用）。
- **单人防误发安全模型**：个人私密飞书租户 + 唯一本人 `owner_open_id` 白名单 + 本地 SQLite WAL 物理约束（`NOT NULL + CHECK`）+ 锁定本人收件人的出站白名单包装器。

---

## 一、真正的一键部署：直接把这段话发给你的 AI

不需要自己记一堆命令。打开你本机的 **Antigravity (AGY)**、**Claude Code** 或 **Codex**，直接复制下面这段话发给它，它会自动完成体检、隔离安装和分步引导（**绝不经手你的飞书 App Secret**）：

```text
请先阅读 GitHub 仓库 https://github.com/KKfor26/feishu-agy-bridge 的 README.md，按里面的步骤帮我在本机部署 feishu-agy-bridge（安全要求：严禁向我索要 App Secret，也不要读取我其他项目的敏感文件）：
1. 只读体检：检查 Python（macOS 用 python3，Windows 用 py -3 或 python，需 >=3.10）、Node.js（需 >=20）、Git，以及本机 Antigravity 客户端是否在线。若有缺失先告诉我。
2. 克隆与隔离安装：将仓库克隆到本地（例如 ~/feishu-agy-bridge），在仓库内的 ./tools/feishu-cli 目录下局部安装锁定版本 @larksuite/cli@1.0.100（不污染全局 npm/pnpm）。
3. 引导我完成飞书配置（不触碰密钥）：
   - 给我展示 README 第二节的批量权限 JSON，让我自己在 open.feishu.cn 建个人免费自建应用、开启机器人、导入权限、记下 App ID/Secret 并先发布一次基础版本；
   - 让我自己在本地交互终端执行 lark-cli --profile agy-bridge config init 输入凭证；
   - 帮我运行 whoami 命令保持长连接在线，再提醒我回飞书控制台把事件订阅切为「使用长连接接收事件」、添加 im.message.receive_v1 并再次发布版本；
   - 我在手机给机器人发一句话后，把自动识别出的 owner_open_id 写入 config/config.json。
4. 跑通自检与离线单测：运行单元测试套件和 doctor 命令确认绿灯。
5. 启动与单条验收：启动 serve，并用当前桌面会话给我发 1 张带 <copy_block> 的测试卡片，等我在手机飞书左滑回「收到」完成端到端闭环验收。
```

---

## 二、飞书开放平台 2 分钟建机器人（注意顺序！）

> **必看避坑点**：飞书控制台在保存「使用长连接接收事件」时，要求本机**已经有一个在线的客户端连上**，否则控制台不让保存！按下面顺序操作一次过：

### 第一阶段：建应用与导权限
1. 用个人账号登录 [飞书开放平台](https://open.feishu.cn/app)（免费个人版即支持自建应用、Card 2.0 与长连接，无需企业认证）。
2. 点击 **创建企业自建应用** → 在 **添加应用能力** 中启用 **机器人**。
3. 进入 **权限管理** → 点击右上角 **批量导入/导出权限** → 粘贴下面最小权限 JSON 一键导入：

```json
{
  "scopes": {
    "tenant": [
      "im:message",
      "im:message:readonly",
      "im:message.p2p_msg:readonly",
      "im:message:send_as_bot"
    ],
    "user": []
  }
}
```

4. 在 **凭证与基础信息** 记下 `App ID` 与 `App Secret`。
5. 先去 **版本管理与发布** 确认「可用范围」包含你自己，创建一个初始版本并发布。

### 第二阶段：本机连上长连接后，再回控制台开事件订阅
6. 在本机执行下面第三节的第 1–2 步，并启动一次 `whoami`（此时本机已连上飞书长连接）。
7. 回到飞书控制台 **事件与回调** → **订阅方式** 选择 **「使用长连接接收事件」** 并保存 → 添加事件 `im.message.receive_v1`（接收消息）。
8. 再次进入 **版本管理与发布** → 创建新版本并发布生效！随后在手机飞书给机器人发一句「你好」，终端里的 `whoami` 会自动打印你的 `owner_open_id`。

---

## 三、手动 4 步快速部署（macOS & Windows）

### 第 1 步：克隆仓库并局部安装 `@larksuite/cli@1.0.100`

**macOS / Linux:**
```bash
git clone https://github.com/KKfor26/feishu-agy-bridge.git
cd feishu-agy-bridge
mkdir -p tools/feishu-cli && npm --prefix tools/feishu-cli install @larksuite/cli@1.0.100
```

**Windows (PowerShell):**
```powershell
git clone https://github.com/KKfor26/feishu-agy-bridge.git
cd feishu-agy-bridge
New-Item -ItemType Directory -Force tools\feishu-cli | Out-Null
npm --prefix tools\feishu-cli install @larksuite/cli@1.0.100
```

### 第 2 步：交互式初始化飞书凭证 + 一键检测 `owner_open_id`

**macOS / Linux:**
```bash
./tools/feishu-cli/node_modules/@larksuite/cli/bin/lark-cli --profile agy-bridge config init
python3 src/feishu_agy_bridge.py whoami
```

**Windows (PowerShell):**
```powershell
.\tools\feishu-cli\node_modules\@larksuite\cli\bin\lark-cli.exe --profile agy-bridge config init
py -3 src/feishu_agy_bridge.py whoami
```

保持 `whoami` 运行，回到飞书控制台完成「使用长连接接收事件」保存与发布，然后用手机飞书给机器人发一句任意消息，终端会直接吐出你的 `"owner_open_id": "ou_xxx"`。

### 第 3 步：填写本地配置 `config/config.json`

复制 `config/config.example.json` 为 `config/config.json`（已写入 `.gitignore`，绝不会被 git 提交），填入刚拿到的 `owner_open_id`，并把你不想让正文外发云端的私密目录写进 `private_paths`：

```json
{
  "feishu_profile": "agy-bridge",
  "owner_open_id": "ou_替换成whoami打印出的open_id",
  "poll_interval_sec": 2.5,
  "completion_stable_sec": 5.0,
  "new_window_model": "flash",
  "private_paths": [
    "~/Documents/Private",
    "~/Work/Confidential"
  ],
  "private_keywords": [
    "[#private]",
    "[#私密]"
  ],
  "redact_literals": []
}
```

### 第 4 步：单测、体检与启动

**macOS / Linux:**
```bash
python3 -m unittest discover -s tests -v
python3 src/feishu_agy_bridge.py doctor
python3 src/feishu_agy_bridge.py serve
```

**Windows (PowerShell):**
```powershell
py -3 -m unittest discover -s tests -v
py -3 src/feishu_agy_bridge.py doctor
py -3 src/feishu_agy_bridge.py serve
```

> **后台常驻建议**  
> - **macOS**：用 `LaunchAgent`（`~/Library/LaunchAgents/`）托管 `python3 src/feishu_agy_bridge.py serve`，避免关闭桌面客户端或终端时顺带杀掉守护进程。  
> - **Windows**：可用「任务计划程序」或将 `pythonw.exe` 快捷方式放入启动文件夹（`shell:startup`）实现开机无黑窗自启；`serve` 已内置断线指数退避自动重连。

---

## 四、日常高频用法

| 你在手机飞书做什么 | 系统怎么响应 |
| :--- | :--- |
| **左滑引用任意桌面卡片**并回复追问 | 活跃窗口空闲时直接唤醒原对话；忙态自动按先后顺序排队并在本轮结束后自动续跑；已归档会话自动新建置顶续接窗 |
| **长按卡片下方独立短气泡** | 整条纯文本一键复制，告别在手机长卡片里艰难选字；左滑引用短气泡同样精准溯源回原桌面窗口 |
| 发送 `#桌面`（或 `#sessions`） | 实时列出电脑端最近活跃的顶层 Antigravity 会话脱敏清单（带序号） |
| 引用 `#桌面` 菜单回复 `1 你的指令`，或发 `#续接 1 你的指令` | 按序号把追问直接送进对应的电脑桌面窗口 |
| 在桌面 AI 输出中写入独立行 `<copy_block>...</copy_block>` | 发卡时自动剥离块内纯文本，主卡送达后串行回一条纯文本短气泡并反向绑定主卡 |

**桌面会话主动推卡给手机（经过白名单防误发包装器，自动锁定配置中的 `profile` 与本人 `owner_open_id`）：**
```bash
node bin/feishu-send.mjs im +messages-send \
  --as bot \
  --msg-type interactive \
  --content -
```

---

## 五、架构原理、已知边界与延伸阅读

### 核心架构图

```mermaid
flowchart LR
    Phone["手机飞书\n(左滑引用 / 长按短气泡)"] <-->|官方出站 WebSocket| Bridge["feishu_agy_bridge.py\n(白名单鉴权 + 三轨路由 + FIFO)"]
    Bridge <-->|SQLite WAL\nNOT NULL + CHECK| DB[("data/bridge_state.db")]
    Bridge <-->|localhost Connect-RPC\n零代理直连| AGY["桌面 Antigravity\nLanguageServer"]
    AGY -->|bin/feishu-send.mjs\n出站白名单包装器| Phone
```

### 已知边界（务必在部署前了解）
- **出站包装器防误发，不防拥有任意 shell 权限的恶意智能体**：`bin/feishu-send.mjs` 锁定了配置 `profile`、本人收件人与白名单参数，用于防止受管路径上的 AI 误操作或漏带私密分级；如果同一操作系统账号下的进程本身拥有完整 shell 权限，理论上仍可直接调用底层 `lark-cli`。建议仅在个人私密单人飞书租户中使用，并在你的 AI 客户端规则中禁止绕过包装器直接调用 `lark-cli`。
- **入站信任边界**：本桥接器默认启用本人 `owner_open_id` 白名单 + 1 对 1 私聊校验 + 官方出站长连接（本机无公网端口）。请注意保护个人飞书账号安全，手机遗失或账号异常时应立即停用 `serve` 并在飞书开放平台重置 `App Secret`。
- **平台与 CLI 版本说明**：飞书 `im +messages-mget` 与 `im +messages-reply` 行为基于 `@larksuite/cli@1.0.100`（`2026-12-06`）实测；后续升级 CLI 版本前请先用 `--dry-run` 复核。
- **本地状态库迁移**：若需在存量老表上新增 SQLite `NOT NULL` / `CHECK` 约束，请先用 SQLite `.backup` 备份并走重建表迁移。

### 延伸阅读（本仓库 `docs/` 已收录）
1. **[一次本地网关重构与两轮异构评审实录](docs/engineering-retrospective.md)**：完整复盘为什么先做零扰民真机探针、两轮不同家族模型独立评审挖出了哪 6 个隐蔽坑，以及为什么拒绝了评审要求上的分布式 2PC。
2. **[高可靠 AI 工程闭环 SOP 与异构独立评审筛刺手册](docs/high-reliability-ai-sop.md)**：可直接拖进你下一个复杂 AI 项目的标准开发 SOP（含开局探针模板、前置威胁模型的无菌评审模板、「三修三不修」筛刺表与 7 条通用工程暗坑台账）。

---

## License

[MIT](LICENSE)
