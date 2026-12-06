# 文渊阁 (WenYuanGe)

> **你的多 Agent 赛博书房与随身指挥台**：电脑端是常驻运转的「赛博书房」，多路 AI 在里面跑任务、主动往手机飞书报进展和待拍板卡片；你在外面当总指挥——左滑卡片回一句，原窗口接着往下跑；路上冒出新想法，随手发过去也能直接跟进。

- **左滑接话续跑**：引用任意卡片或短气泡直连电脑原会话；忙时严序排队、跑完自动释放，归档会话自动建置顶续接窗。
- **免选字纯文本拆泡**：输出里的 `<copy_block>` 自动拆成卡片下方独立纯文本短气泡，手机长按整条复制，不再艰难划屏选字。
- **多 Agent 底座 + 零公网部署**：原生接入桌面 **Antigravity (AGY)**，同时预置 **Codex / Claude Code** 多引擎路由与本地私密目录不出站门禁；走免费版飞书官方长连接，零公网 IP、零第三方 Python 依赖（支持 macOS & Windows）。

### 思想源流与致谢（Inspiration & Credits）
- **核心范式源自 [数字生命卡兹克 / `KKKKhazix/agent-autoloop`](https://github.com/KKKKhazix/agent-autoloop)**：受其“AI 后台跑完递卡片等拍板、挂起期间 0 Token”的异步自动化中台架构启发，本仓库把“手机飞书无缝接回本地桌面会话 + 多 Agent 续聊 + 免选字复制”抽离为开箱即用的轻量网关。
- **场景打磨源自社群群友共创**：受群友关于**跨端/多窗口上下文同步 Skill**与手机端飞书卡片选字痛点的真实需求碰撞而催生。

---

## 一、一键部署：直接把这段话复制发给你的 AI

打开本机的 **Antigravity (AGY)**、**Claude Code** 或 **Codex**，直接复制下面一段发给它，即可全自动体检、安装并分步引导（**绝不向 AI 泄露你的飞书 App Secret**）：

```text
请读取 GitHub 仓库 https://github.com/KKfor26/wenyuange 的 README.md，帮我在本机部署「文渊阁 (WenYuanGe)」（安全底线：严禁向我索要 App Secret，也不要读取我其他项目文件）：
1. 只读体检：检查 Python >=3.10（macOS 用 python3，Windows 用 py -3）、Node.js >=20、Git，以及本机 Antigravity / Codex / Claude CLI 状态。
2. 克隆与隔离安装：克隆仓库到本地 ~/wenyuange，在 ./tools/feishu-cli 局部安装锁定版本 @larksuite/cli@1.0.100（不改全局环境）。
3. 引导飞书配置（不触碰密钥）：给我 README 第二节的批量权限 JSON，引导我在 open.feishu.cn 建个人免费机器人并先发布基础版；让我自己在本机终端跑 lark-cli --profile wenyuange config init 填凭证；随后跑 whoami 保持长连接在线，提醒我回控制台保存「长连接接收事件」+ im.message.receive_v1 并再次发布；我给机器人发一句话后，自动把识别出的 owner_open_id 写入 config/config.json。
4. 验收上线：运行单元测试和 doctor 确认绿灯，启动 serve，并给我发 1 张带 <copy_block> 的测试卡完成手机端「收到」闭环验收。
```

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

# 3. 复制配置模板并填入 owner_open_id 与不想外发的 private_paths（按需开启 codex / claude）
cp config/config.example.json config/config.json

# 4. 单测、体检与启动
python3 -m unittest discover -s tests -v
python3 src/wenyuange.py doctor
python3 src/wenyuange.py serve
```

> **常驻提示**：macOS 推荐用 `LaunchAgent` 托管 `serve`；Windows 可用 `pythonw.exe` 放进 `shell:startup` 或任务计划程序，内置断线指数退避重连。

---

## 四、日常调度口令速查

| 手机飞书操作 | 效果 |
| :--- | :--- |
| **左滑引用任意卡片或短气泡** + 回复 | 活跃窗口直接唤醒（忙时 FIFO 自动排队）；归档会话自动新建置顶续接窗 |
| **长按卡片下方独立纯文本短气泡** | 一键整条复制（由桌面输出中的 `<copy_block>...</copy_block>` 自动拆出） |
| `#桌面`（或 `#sessions`） | 列出电脑端活跃 Antigravity 顶层会话清单；引用回 `1 你的指令` 或 `#续接 1 ...` 精准接管 |
| `#codex <指令>` / `#claude <指令>` | 直接派发任务给本地 Codex CLI / Claude Code（需在 `config.json` 开启），左滑卡片可继续追问 |

**桌面端主动推卡（自动锁定本人收件人与防误发门禁）：**
```bash
node bin/feishu-send.mjs im +messages-send --as bot --msg-type interactive --content -
```

---

## 五、架构、边界与延伸阅读

```mermaid
flowchart LR
    Phone["手机飞书\n(左滑接话 / 抛新想法)"] <-->|官方出站 WebSocket| Bus["文渊阁 wenyuange.py\n(本人白名单 + 三轨路由 + FIFO)"]
    Bus <-->|SQLite WAL\nNOT NULL + CHECK| DB[("data/bridge_state.db")]
    Bus <-->|localhost Connect-RPC| AGY["Antigravity 桌面会话"]
    Bus <-->|本地 CLI 适配器| Multi["Codex / Claude Code"]
    AGY -->|bin/feishu-send.mjs| Phone
```

- **已知边界**：面向单人个人工作站，靠「私密单人租户 + 本人 `owner_open_id` 白名单 + 官方出站长连接（无公网端口）」收口；`bin/feishu-send.mjs` 防受管路径误发，不防同账号恶意 shell 进程绕过；飞书接口基于 `@larksuite/cli@1.0.100`（`2026-12-06`）实测。
- **延伸阅读（已收录 `docs/`）**：
  - [一次本地网关重构与两轮异构评审实录](docs/engineering-retrospective.md)
  - [高可靠 AI 工程闭环 SOP 与异构独立评审筛刺手册](docs/high-reliability-ai-sop.md)

MIT License
