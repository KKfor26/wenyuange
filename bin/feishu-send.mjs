#!/usr/bin/env node
/**
 * Allowlist-first outbound Feishu (Lark) CLI wrapper for desktop Antigravity sessions.
 *
 * Security invariants:
 * 1. Normalizes all flags (splits `=`, lowercases, rejects single-dash flags and `--`).
 * 2. Hard-blocks `--as user` (including `--as=user` and mixed case).
 * 3. Locks write subcommands strictly to `im +messages-send` and `im +messages-reply` with allowlisted flags only.
 * 4. Locks `--profile` to config profile and locks recipient `--user-id` to configured `owner_open_id`.
 * 5. No env-var bypass: EVERY write call passes through `feishu_agy_bridge.py gate-outbound`.
 * 6. Resolves `@file` once before gating, refuses empty `gated_content`, sends via stdin (`--content -`).
 * 7. Never invokes `.cmd` via shell on Windows (uses native `lark-cli.exe` directly).
 */

import fs from "node:fs";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const REPO_ROOT = path.resolve(path.dirname(__filename), "..");

function loadConfig() {
  const cfgPath = process.env.WENYUANGE_CONFIG || process.env.FEISHU_AGY_CONFIG || path.join(REPO_ROOT, "config", "config.json");
  let raw = {};
  if (fs.existsSync(cfgPath)) {
    try {
      raw = JSON.parse(fs.readFileSync(cfgPath, "utf8"));
    } catch {}
  }
  return {
    profile: String(raw.feishu_profile || process.env.FEISHU_PROFILE || "wenyuange").trim(),
    ownerOpenId: String(raw.owner_open_id || process.env.FEISHU_OWNER_OPEN_ID || "").trim(),
    larkCliBin: String(raw.lark_cli_bin || process.env.LARK_CLI_BIN || "").trim(),
  };
}

function resolveLarkCli(cfg) {
  if (cfg.larkCliBin && fs.existsSync(cfg.larkCliBin)) return cfg.larkCliBin;
  const binName = process.platform === "win32" ? "lark-cli.exe" : "lark-cli";
  const localNative = path.join(REPO_ROOT, "tools", "feishu-cli", "node_modules", "@larksuite", "cli", "bin", binName);
  if (fs.existsSync(localNative)) return localNative;
  if (process.platform === "win32") {
    return "lark-cli.exe"; // Never execute `.cmd` wrappers via shell (BatBadBut defense)
  }
  return "lark-cli";
}

function resolvePythonBin() {
  if (process.env.PYTHON_BIN) return process.env.PYTHON_BIN;
  return process.platform === "win32" ? "python" : "python3";
}

const CFG = loadConfig();
const LARK_BIN = resolveLarkCli(CFG);
const BRIDGE_SCRIPT = path.join(REPO_ROOT, "src", "wenyuange.py");
const rawArgs = process.argv.slice(2);

/** Normalize `--flag=val` into `["--flag", "val"]` and detect disallowed short flags / `--`. */
function normalizeArgs(argv) {
  const tokens = [];
  let sawDoubleDash = false;
  let sawShortFlag = false;
  for (const raw of argv) {
    const s = String(raw ?? "");
    if (s === "--") {
      sawDoubleDash = true;
      continue;
    }
    if (s.startsWith("--") && s.includes("=")) {
      const idx = s.indexOf("=");
      tokens.push(s.slice(0, idx), s.slice(idx + 1));
      continue;
    }
    if (s.startsWith("-") && !s.startsWith("--") && s !== "-") {
      if (s !== "-h") sawShortFlag = true;
    }
    tokens.push(s);
  }
  return { tokens, sawDoubleDash, sawShortFlag };
}

function evaluateCommand(argv) {
  const { tokens, sawDoubleDash, sawShortFlag } = normalizeArgs(argv);
  const lowTokens = tokens.map((t) => t.toLowerCase());

  if (lowTokens.includes("--dry-run") || lowTokens.includes("-h") || lowTokens.includes("--help")) {
    return { mode: "passthrough", tokens };
  }

  // Strictly identify read-only commands vs write commands
  const a0 = lowTokens[0] ?? "";
  const a1 = lowTokens[1] ?? "";
  const isReadOnly =
    (a0 === "event" && a1 === "consume") ||
    (a0 === "im" && ["+messages-mget", "+chat-messages-list"].includes(a1)) ||
    (a0 === "auth" && a1 === "status");
  if (isReadOnly && !sawDoubleDash && !sawShortFlag) {
    return { mode: "passthrough", tokens };
  }

  // Only allow exact write subcommands: `im +messages-send` or `im +messages-reply`
  const isAllowedWriteSubcmd = a0 === "im" && (a1 === "+messages-send" || a1 === "+messages-reply");
  if (!isAllowedWriteSubcmd) {
    return { mode: "block", reason: `Disallowed subcommand (${a0} ${a1}); only 'im +messages-send' and 'im +messages-reply' are permitted.` };
  }
  if (sawDoubleDash || sawShortFlag) {
    return { mode: "block", reason: "Short flags and `--` separator are blocked on write commands." };
  }

  const ALLOWED_WRITE_FLAGS = new Set([
    "--as",
    "--user-id",
    "--message-id",
    "--msg-type",
    "--content",
    "--text",
    "--markdown",
    "--idempotency-key",
    "--format",
    "--json",
    "--reply-in-thread",
  ]);
  const VALUE_FLAGS = new Set([
    "--as",
    "--user-id",
    "--message-id",
    "--msg-type",
    "--content",
    "--text",
    "--markdown",
    "--idempotency-key",
    "--format",
  ]);

  let asIdentity = "";
  let userId = "";
  let messageId = "";
  let msgType = "text";
  let inlineContent = "";
  let inlineText = "";
  let inlineMarkdown = "";
  let hasContent = false;
  let hasText = false;
  let hasMarkdown = false;
  let usesStdin = false;

  for (let i = 2; i < tokens.length; i++) {
    const tok = tokens[i];
    const low = tok.toLowerCase();
    if (!low.startsWith("--")) {
      return { mode: "block", reason: `Unexpected positional argument: ${tok}` };
    }
    if (!ALLOWED_WRITE_FLAGS.has(low)) {
      return { mode: "block", reason: `Flag '${tok}' is not in the outbound allowlist (profile/chat-id/media flags blocked).` };
    }
    if (VALUE_FLAGS.has(low)) {
      if (i + 1 >= tokens.length) {
        return { mode: "block", reason: `Missing value for flag '${tok}'.` };
      }
      const val = tokens[++i];
      if (low === "--as") asIdentity = val.trim().toLowerCase();
      if (low === "--user-id") userId = val.trim();
      if (low === "--message-id") messageId = val.trim();
      if (low === "--msg-type") msgType = val.trim().toLowerCase();
      if (low === "--content") {
        hasContent = true;
        inlineContent = val;
        if (val === "-") usesStdin = true;
      }
      if (low === "--text") {
        hasText = true;
        inlineText = val;
        if (val === "-") usesStdin = true;
      }
      if (low === "--markdown") {
        hasMarkdown = true;
        inlineMarkdown = val;
        if (val === "-") usesStdin = true;
      }
    }
  }

  if (asIdentity === "user") {
    return { mode: "block", reason: "`--as user` outbound messaging is hard-blocked." };
  }

  // Lock recipient to configured `owner_open_id` so AI cannot message arbitrary users or work chats!
  if (a1 === "+messages-send") {
    if (!CFG.ownerOpenId || CFG.ownerOpenId.startsWith("ou_replace")) {
      return { mode: "block", reason: "owner_open_id is not configured in config/config.json." };
    }
    if (userId && userId !== CFG.ownerOpenId) {
      return { mode: "block", reason: "Recipient mismatch: outbound sends are locked strictly to configured owner_open_id." };
    }
  }

  const convId = (process.env.ANTIGRAVITY_CONVERSATION_ID ?? "").trim() || "__UNKNOWN_ENV_STRIPPED__";
  return {
    mode: "gated",
    meta: {
      subcmd: a1,
      tokens,
      convId,
      userId: CFG.ownerOpenId,
      messageId,
      msgType: (hasText || hasMarkdown) && !hasContent ? "text" : msgType,
      inlineContent,
      inlineText,
      inlineMarkdown,
      hasContent,
      hasText,
      hasMarkdown,
      usesStdin,
    },
  };
}

function resolveMaybeAtFile(val) {
  const s = String(val ?? "");
  if (s.startsWith("@") && s.length > 1) {
    const abs = path.resolve(s.slice(1));
    return fs.readFileSync(abs, "utf8");
  }
  return s;
}

function buildGatedArgs(meta, effMsgType) {
  const out = ["--profile", CFG.profile, "im", meta.subcmd, "--as", "bot"];
  if (meta.subcmd === "+messages-send") {
    out.push("--user-id", meta.userId);
  } else if (meta.messageId) {
    out.push("--message-id", meta.messageId);
  }
  for (let i = 2; i < meta.tokens.length; i++) {
    const low = meta.tokens[i].toLowerCase();
    if (low === "--idempotency-key" && i + 1 < meta.tokens.length) {
      out.push("--idempotency-key", meta.tokens[++i].slice(0, 48));
    } else if (low === "--reply-in-thread") {
      out.push("--reply-in-thread");
    } else if (["--as", "--user-id", "--message-id", "--msg-type", "--content", "--text", "--markdown", "--format"].includes(low)) {
      i++; // skip value
    }
  }
  out.push("--msg-type", effMsgType, "--content", "-");
  return out;
}

function runPreSendGate(meta, rawPayload) {
  const argv = [
    BRIDGE_SCRIPT,
    "gate-outbound",
    "--conversation-id",
    meta.convId,
    "--msg-type",
    meta.msgType,
    "--stdin-payload",
  ];
  if (meta.subcmd === "+messages-reply" && meta.messageId) {
    argv.push("--reply-target-id", meta.messageId);
  }
  const res = spawnSync(resolvePythonBin(), argv, {
    input: rawPayload.slice(0, 64 * 1024),
    encoding: "utf8",
    timeout: 8000,
    stdio: ["pipe", "pipe", "pipe"],
    windowsHide: true,
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
  });
  if (res.status !== 0 || !res.stdout) {
    return { ok: false, allow_send: false, error: (res.stderr || "gate_failed").trim().slice(0, 200) };
  }
  try {
    return JSON.parse(res.stdout);
  } catch (err) {
    return { ok: false, allow_send: false, error: `invalid_gate_json:${err.message}` };
  }
}

function sendCopyBubblesSerially(cardMsgId, bindingId, copyBlocks) {
  const bubbleIds = [];
  if (!Array.isArray(copyBlocks) || copyBlocks.length === 0) return bubbleIds;
  for (let idx = 0; idx < Math.min(copyBlocks.length, 2); idx++) {
    const pureText = String(copyBlocks[idx] ?? "").trim();
    if (!pureText) continue;
    const idemp = `cpbub-${String(bindingId || cardMsgId).slice(-24)}-${idx}`.slice(0, 48);
    const res = spawnSync(
      LARK_BIN,
      [
        "--profile",
        CFG.profile,
        "im",
        "+messages-reply",
        "--message-id",
        cardMsgId,
        "--as",
        "bot",
        "--idempotency-key",
        idemp,
        "--text",
        "-",
      ],
      {
        input: pureText,
        encoding: "utf8",
        timeout: 20_000,
        stdio: ["pipe", "pipe", "pipe"],
        windowsHide: true,
      },
    );
    if (res.status === 0 && res.stdout) {
      try {
        const obj = JSON.parse(res.stdout);
        const bmid = String(obj?.data?.message_id ?? "").trim();
        if (bmid.startsWith("om_")) bubbleIds.push(bmid);
      } catch {}
    }
  }
  return bubbleIds;
}

function finalizeOutbound(gateRes, cardMsgId, bubbleIds) {
  if (!cardMsgId || !cardMsgId.startsWith("om_")) return;
  const argv = [
    BRIDGE_SCRIPT,
    "finalize-outbound",
    "--binding-id",
    String(gateRes.binding_id || ""),
    "--card-message-id",
    cardMsgId,
    "--conversation-id",
    String(gateRes.conversation_id || ""),
    "--domain-tier",
    String(gateRes.domain_tier || "restricted"),
    "--workspace-cue",
    String(gateRes.workspace_cue || ""),
    "--excerpt",
    String(gateRes.excerpt || ""),
  ];
  for (const bmid of bubbleIds) {
    argv.push("--bubble-message-id", bmid);
  }
  spawnSync(resolvePythonBin(), argv, {
    encoding: "utf8",
    timeout: 6000,
    stdio: ["ignore", "ignore", "ignore"],
    windowsHide: true,
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
  });
}

const policy = evaluateCommand(rawArgs);

if (policy.mode === "block") {
  process.stderr.write(`[wenyuange-gate] Blocked: ${policy.reason}\n`);
  process.exit(1);
} else if (policy.mode === "passthrough") {
  const argsWithProfile = ["--profile", CFG.profile, ...policy.tokens];
  const child = spawn(LARK_BIN, argsWithProfile, { stdio: "inherit", windowsHide: true });
  for (const sig of ["SIGINT", "SIGTERM"]) {
    process.on(sig, () => {
      try {
        child.kill();
      } catch {}
    });
  }
  child.on("error", (err) => {
    process.stderr.write(`[wenyuange-gate] Spawn error: ${err.message}\n`);
    process.exit(1);
  });
  child.on("exit", (code) => process.exit(code ?? 1));
} else {
  const meta = policy.meta;
  const MAX_BYTES = 64 * 1024;
  const runTracked = (stdinBuf) => {
    let rawPayload = "";
    try {
      if (meta.usesStdin) {
        const s = stdinBuf.toString("utf8");
        rawPayload = (meta.hasText || meta.hasMarkdown) && !meta.hasContent ? JSON.stringify({ text: s }) : s;
      } else if (meta.hasContent) {
        rawPayload = resolveMaybeAtFile(meta.inlineContent);
      } else if (meta.hasText) {
        rawPayload = JSON.stringify({ text: resolveMaybeAtFile(meta.inlineText) });
      } else if (meta.hasMarkdown) {
        rawPayload = JSON.stringify({ text: resolveMaybeAtFile(meta.inlineMarkdown) });
      }
    } catch (err) {
      process.stderr.write(`[wenyuange-gate] Payload read blocked: ${err.message}\n`);
      process.exit(1);
    }

    const gateRes = runPreSendGate(meta, rawPayload);
    if (!gateRes.allow_send) {
      process.stderr.write(`[wenyuange-gate] Blocked (${gateRes.reason || gateRes.error || "restricted"})\n`);
      process.exit(1);
    }
    const payloadToSend = typeof gateRes.gated_content === "string" ? gateRes.gated_content : "";
    if (!payloadToSend) {
      process.stderr.write("[wenyuange-gate] Blocked (empty gated_content)\n");
      process.exit(1);
    }

    const sendArgs = buildGatedArgs(meta, String(gateRes.msg_type || meta.msgType || "text"));
    const sendProc = spawnSync(LARK_BIN, sendArgs, {
      input: payloadToSend,
      encoding: "utf8",
      timeout: 30_000,
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    if (sendProc.stdout) process.stdout.write(sendProc.stdout);
    if (sendProc.stderr) process.stderr.write(sendProc.stderr);
    const code = sendProc.status ?? 1;

    if (code === 0 && sendProc.stdout) {
      try {
        const outObj = JSON.parse(sendProc.stdout);
        const cardMsgId = String(outObj?.data?.message_id ?? "").trim();
        if (cardMsgId.startsWith("om_")) {
          const bubbleIds = sendCopyBubblesSerially(cardMsgId, gateRes.binding_id, gateRes.copy_blocks);
          finalizeOutbound(gateRes, cardMsgId, bubbleIds);
        }
      } catch {}
    }
    process.exit(code);
  };

  if (meta.usesStdin) {
    const chunks = [];
    let total = 0;
    process.stdin.on("data", (c) => {
      if (total < MAX_BYTES) {
        chunks.push(c);
        total += c.length;
      }
    });
    process.stdin.on("end", () => runTracked(Buffer.concat(chunks)));
    process.stdin.on("error", () => runTracked(Buffer.concat(chunks)));
  } else {
    runTracked(Buffer.alloc(0));
  }
}
