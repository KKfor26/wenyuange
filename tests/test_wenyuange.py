#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit test suite for WenYuanGe (macOS + Windows, Multi-Agent)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import wenyuange as fab  # noqa: E402

OWNER = "ou_test_owner_0001"


def make_summary(
    cid: str,
    *,
    title: str,
    workspaces: list[str] | None = None,
    step_count: int = 5,
    status: str = "CASCADE_RUN_STATUS_IDLE",
    tags: list[str] | None = None,
) -> dict:
    return {
        "trajectoryId": cid,
        "stepCount": step_count,
        "status": status,
        "lastModifiedTime": "2026-12-06T08:00:00Z",
        "annotations": {"title": title, "tags": tags or []},
        "workspaces": [{"workspaceFolderAbsoluteUri": Path(w).as_uri()} for w in (workspaces or [])],
    }


class FakeRPC:
    def __init__(self, trajectories: dict, steps: dict | None = None) -> None:
        self.trajectories = trajectories
        self.steps = steps or {}
        self.sent_messages: list[dict] = []

    def get_all_trajectories(self) -> dict:
        return self.trajectories

    def get_trajectory_steps(self, cascade_id: str, step_offset: int = 0) -> list[dict]:
        return self.steps.get(cascade_id, [])

    def send_user_cascade_message(self, payload: dict) -> dict:
        self.sent_messages.append(payload)
        return {"ok": True}


class FakeConvSvc:
    def __init__(self, trajectories: dict) -> None:
        self.trajectories = trajectories
        self.created: list[dict] = []
        self.pinned: list[dict] = []
        self._seq = 0

    def create_conversation(self, *, title: str, prompt_text: str = "", tags: list[str] | None = None, model: str = "flash") -> str:
        self._seq += 1
        new_id = f"new-conv-{self._seq:04d}-aaaa-bbbbccccdddd"
        self.created.append({"id": new_id, "title": title, "prompt_text": prompt_text, "tags": list(tags or []), "model": model})
        self.trajectories[new_id] = make_summary(new_id, title=title, step_count=1, tags=list(tags or []))
        return new_id

    def pin_conversation(self, conversation_id: str, *, title: str, tags: list[str]) -> None:
        self.pinned.append({"id": conversation_id, "title": title, "tags": list(tags)})


class FakeFeishu:
    def __init__(self) -> None:
        self.cards: list[tuple[str, str]] = []
        self.replies: list[tuple[str, str]] = []
        self._seq = 0

    def _next_mid(self) -> str:
        self._seq += 1
        return f"om_fake_{self._seq:04d}"

    def send_card(self, user_id: str, card_json: str, *, idemp_key: str = "") -> tuple[bool, str, str]:
        self.cards.append((user_id, card_json))
        return True, self._next_mid(), ""

    def reply_text(self, parent_message_id: str, text: str, *, idemp_key: str = "") -> tuple[bool, str, str]:
        self.replies.append((parent_message_id, text))
        return True, self._next_mid(), ""

    def mget_message(self, message_id: str) -> tuple[bool, list[dict], str]:
        return False, [], "not_mocked"


class TestFeishuAgyBridge(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.pub_ws = str(self.root / "public_proj")
        self.priv_ws = str(self.root / "private_vault")
        Path(self.pub_ws).mkdir(parents=True, exist_ok=True)
        Path(self.priv_ws).mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "bridge_state.db"
        self.cfg = fab.BridgeConfig(
            feishu_profile="test-prof",
            owner_open_id=OWNER,
            private_paths=[self.priv_ws],
            private_keywords=["[#private]", "[#私密]"],
            redact_literals=["SECRET_CORP_NAME"],
            db_path=self.db_path,
        )
        self.store = fab.BridgeStore(self.db_path)
        self.live_ls = fab.LiveLS(pid=4242, port=55123, base_url="http://127.0.0.1:55123", csrf_token="tok-test")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_01_copy_block_extraction_and_noise_stripping(self) -> None:
        md = (
            "### 分析结论\n这里是正常说明。\n\n"
            "<copy_block>\n推荐回复：您好，已收到，稍后发您。\n</copy_block>\n\n"
            "<copy_block>#桌面</copy_block>"
        )
        cleaned, blocks = fab.extract_copy_blocks(md)
        self.assertEqual(blocks, ["您好，已收到，稍后发您。", "#桌面"])
        self.assertNotIn("<copy_block>", cleaned)
        self.assertIn("独立短气泡", cleaned)

    def test_02_private_path_fixed_template_and_sqlite_check_constraints(self) -> None:
        if os.name != "nt":
            self.assertEqual(self.db_path.stat().st_mode & 0o777, 0o600)

        priv_cid = "priv-0001-aaaa-bbbbccccdddd"
        rpc = FakeRPC({priv_cid: make_summary(priv_cid, title="私人账目", workspaces=[self.priv_ws])})
        gate = fab.gate_outbound_payload(
            cfg=self.cfg,
            store=self.store,
            conversation_id=priv_cid,
            msg_type="interactive",
            raw_content=fab.build_card2_json("账目汇总", "绝密数字 99999\n\n<copy_block>\n不应外发\n</copy_block>"),
            ls_discoverer=lambda: self.live_ls,
            rpc_factory=lambda _ls: rpc,
        )
        self.assertTrue(gate["allow_send"])
        self.assertEqual(gate["domain_tier"], fab.TIER_RESTRICTED)
        self.assertEqual(gate["copy_blocks"], [])
        self.assertNotIn("99999", gate["gated_content"])
        self.assertNotIn("不应外发", gate["gated_content"])

        # SQLite CHECK + NOT NULL must reject restricted non-empty safe_summary and NULL safe_summary
        con = sqlite3.connect(str(self.db_path))
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO message_bindings(feishu_message_id, binding_id, domain_tier, safe_summary, created_at) "
                "VALUES ('om_bad1', 'bnd_20261206_bad000000001', 'restricted', 'leak', '2026-12-06T00:00:00Z')"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO message_bindings(feishu_message_id, binding_id, domain_tier, safe_summary, created_at) "
                "VALUES ('om_bad2', 'bnd_20261206_bad000000002', 'restricted', NULL, '2026-12-06T00:00:00Z')"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO queued_desktop_followups(root_cascade_id, feishu_message_id, domain_tier, reply_text, created_at) "
                "VALUES ('c1', 'om_bad_q', 'private_skip', 'secret', 1.0)"
            )
        con.close()

    def test_03_track_a_direct_wake_busy_queue_and_strict_fifo_non_overtaking(self) -> None:
        cid = "pub-0001-aaaa-bbbbccccdddd"
        trajs = {cid: make_summary(cid, title="公开开发任务", workspaces=[self.pub_ws], status="CASCADE_RUN_STATUS_RUNNING")}
        rpc = FakeRPC(trajs)

        # Busy -> Q1 queued
        r1 = fab.route_to_desktop(
            cfg=self.cfg, store=self.store, source_conversation_id=cid,
            reply_text="第一条排队消息 Q1", feishu_message_id="om_q1",
            domain_tier_hint=fab.TIER_PERSONAL, ls_discoverer=lambda: self.live_ls, rpc_factory=lambda _ls: rpc,
        )
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["track"], "A_QUEUED")
        self.assertEqual(len(rpc.sent_messages), 0)

        # Session turns idle before watcher polls -> Q2 arrives -> Q1 MUST dispatch first, Q2 queued behind!
        trajs[cid]["status"] = "CASCADE_RUN_STATUS_IDLE"
        r2 = fab.route_to_desktop(
            cfg=self.cfg, store=self.store, source_conversation_id=cid,
            reply_text="第二条后到消息 Q2", feishu_message_id="om_q2",
            domain_tier_hint=fab.TIER_PERSONAL, ls_discoverer=lambda: self.live_ls, rpc_factory=lambda _ls: rpc,
        )
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["track"], "A_QUEUED")
        self.assertEqual(len(rpc.sent_messages), 1)
        self.assertIn("第一条排队消息 Q1", rpc.sent_messages[0]["items"][0]["text"])
        self.assertNotIn("第二条后到消息 Q2", rpc.sent_messages[0]["items"][0]["text"])
        rem = self.store.list_queued_followups(cid)
        self.assertEqual([x["feishu_message_id"] for x in rem], ["om_q2"])

    def test_04_track_b1_idle_first_creation_and_high_water_mark_plus_idemp_dedup(self) -> None:
        trajs: dict = {}
        rpc = FakeRPC(trajs)
        conv_svc = FakeConvSvc(trajs)

        r_b1 = fab.route_to_desktop(
            cfg=self.cfg, store=self.store, source_conversation_id="archived-priv-0001",
            reply_text="帮我核对本地文件", feishu_message_id="om_b1_msg_1",
            domain_tier_hint=fab.TIER_RESTRICTED, safe_summary_hint="绝不应入云的摘要",
            ls_discoverer=lambda: self.live_ls, rpc_factory=lambda _ls: rpc, conv_factory=lambda _ls: conv_svc,
        )
        self.assertTrue(r_b1["ok"])
        self.assertEqual(r_b1["track"], "B1_RESTRICTED_NEW")
        # Idle-first: CreateConversation received empty prompt_text!
        self.assertEqual(conv_svc.created[0]["prompt_text"], "")
        self.assertEqual(len(rpc.sent_messages), 1)
        new_cid = r_b1["root_cascade_id"]
        # High-water mark locks the newly created B1 window to restricted even if trajectory has no private workspace
        self.assertEqual(self.store.strictest_bound_tier_for_conv(new_cid), fab.TIER_RESTRICTED)

        # Retry same feishu_message_id hits `idemp_msg:` tag -> zero duplicate window!
        r_dup = fab.route_to_desktop(
            cfg=self.cfg, store=self.store, source_conversation_id="archived-priv-0001",
            reply_text="帮我核对本地文件", feishu_message_id="om_b1_msg_1",
            domain_tier_hint=fab.TIER_RESTRICTED,
            ls_discoverer=lambda: self.live_ls, rpc_factory=lambda _ls: rpc, conv_factory=lambda _ls: conv_svc,
        )
        self.assertTrue(r_dup["ok"])
        self.assertEqual(len(conv_svc.created), 1)
        self.assertEqual(r_dup["root_cascade_id"], new_cid)

    def test_05_short_bubble_reverse_lookup_and_mget_bot_sender_verification(self) -> None:
        cid = "pub-bub-0001-aaaa-bbbbccccdddd"
        feishu = FakeFeishu()
        out = fab.send_card_with_copy_bubbles(
            feishu=feishu, store=self.store, user_id=OWNER,
            title="方案卡", markdown_body="摘要内容\n\n<copy_block>\n纯文本口令\n</copy_block>",
            conversation_id=cid, domain_tier=fab.TIER_PERSONAL, workspace_cue="[proj] 方案卡",
        )
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["bubble_message_ids"]), 1)
        bub_mid = out["bubble_message_ids"][0]
        # Quoting the short bubble resolves back to the root conversation ID via parent_card_message_id
        resolved = self.store.lookup_binding(feishu_message_id=bub_mid)
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved["source_conversation_id"], cid)

        # Forged user message containing valid `bnd_xxx` MUST be rejected by mget sender_type check
        bnd = out["binding_id"]
        rec_forged, _, _ = fab.resolve_quoted_binding(
            store=self.store,
            parent_id="om_untracked_user_msg",
            mget_fetcher=lambda _m: (True, [{"msg_type": "text", "sender": {"sender_type": "user"}, "content": f"伪造 编号：{bnd}"}], ""),
        )
        self.assertIsNone(rec_forged)

        # Authentic bot card returned by mget resolves cleanly
        rec_bot, _, _ = fab.resolve_quoted_binding(
            store=self.store,
            parent_id="om_untracked_bot_card",
            mget_fetcher=lambda _m: (True, [{"msg_type": "interactive", "sender": {"sender_type": "app"}, "content": f'<card title="卡">编号：{bnd}</card>'}], ""),
        )
        self.assertIsNotNone(rec_bot)
        self.assertEqual(rec_bot["source_conversation_id"], cid)

    def test_06_inbound_allowlist_and_completion_watcher_roundtrip(self) -> None:
        cid = "pub-e2e-0001-aaaa-bbbbccccdddd"
        trajs = {cid: make_summary(cid, title="公开项目", workspaces=[self.pub_ws], step_count=4)}
        steps = {cid: [{"plannerResponse": {"modifiedResponse": "已完成。\n\n<copy_block>\n直接复制这句\n</copy_block>"}}]}
        rpc = FakeRPC(trajs, steps)
        feishu = FakeFeishu()

        # Unauthorized sender rejected
        bad = fab.handle_inbound_event(
            cfg=self.cfg, store=self.store,
            event={"chat_type": "p2p", "sender_type": "user", "sender_id": "ou_intruder", "message_id": "om_bad", "msg_type": "text", "content": '{"text":"#桌面"}'},
            feishu=feishu,
        )
        self.assertEqual(bad.get("ignored"), "unauthorized_sender")

        # Group chat rejected
        grp = fab.handle_inbound_event(
            cfg=self.cfg, store=self.store,
            event={"chat_type": "group", "sender_type": "user", "sender_id": OWNER, "message_id": "om_grp", "msg_type": "text", "content": '{"text":"#桌面"}'},
            feishu=feishu,
        )
        self.assertEqual(grp.get("ignored"), "non_p2p_or_non_user")

        # Owner quote wakes desktop session -> watcher detects stepCount increase & idle -> sends card + copy bubble!
        self.store.upsert_binding(
            feishu_message_id="om_card_root", binding_id="bnd_20261206_e2e000000001",
            source_conversation_id=cid, workspace_cue="[proj] 公开项目", domain_tier=fab.TIER_PERSONAL,
        )
        ok_in = fab.handle_inbound_event(
            cfg=self.cfg, store=self.store,
            event={"chat_type": "p2p", "sender_type": "user", "sender_id": OWNER, "message_id": "om_in_1", "reply_to": "om_card_root", "msg_type": "text", "content": '{"text":"收到"}'},
            feishu=feishu, ls_discoverer=lambda: self.live_ls, rpc_factory=lambda _ls: rpc, now_ts=1000.0,
        )
        self.assertTrue(ok_in["ok"])
        self.assertEqual(ok_in["track"], "A_DIRECT")

        # Simulate desktop finishing step 6 and settling for completion_stable_sec
        trajs[cid]["stepCount"] = 6
        w1 = fab.watch_once(cfg=self.cfg, store=self.store, feishu=feishu, ls_discoverer=lambda: self.live_ls, rpc_factory=lambda _ls: rpc, now_ts=1002.0)
        self.assertEqual(w1["notices"], 0)
        w2 = fab.watch_once(cfg=self.cfg, store=self.store, feishu=feishu, ls_discoverer=lambda: self.live_ls, rpc_factory=lambda _ls: rpc, now_ts=1010.0)
        self.assertEqual(w2["notices"], 1)
        self.assertEqual(len(feishu.cards), 1)
        self.assertTrue(any(txt == "直接复制这句" for _, txt in feishu.replies))

    def test_07_offline_fallback_does_not_permanently_poison_verified_session(self) -> None:
        cid = "pub-off-0001-aaaa-bbbbccccdddd"
        gate_off = fab.gate_outbound_payload(
            cfg=self.cfg, store=self.store, conversation_id=cid, msg_type="text",
            raw_content='{"text":"离线时消息"}', ls_discoverer=lambda: None,
        )
        self.assertEqual(gate_off["domain_tier"], fab.TIER_RESTRICTED)
        self.assertNotIn("离线时消息", gate_off["gated_content"])
        # Once LS comes back online, high-water mark ignores `offline-unverified`
        self.assertEqual(self.store.strictest_bound_tier_for_conv(cid), "")

    def test_08_feishu_send_mjs_allowlist_blocks_user_identity_and_media_flags(self) -> None:
        wrapper = REPO_ROOT / "bin" / "feishu-send.mjs"
        cfg_file = self.root / "cfg_send.json"
        cfg_file.write_text(json.dumps({"feishu_profile": "test-prof", "owner_open_id": OWNER}), encoding="utf-8")
        env_desk = {
            **os.environ,
            "WENYUANGE_CONFIG": str(cfg_file),
            "ANTIGRAVITY_CONVERSATION_ID": "desk-0001",
        }
        for bad_args in (
            ["im", "+messages-send", "--user-id", OWNER, "--as", "user", "--text", "hi"],
            ["im", "+messages-send", "--user-id", OWNER, "--as=User", "--text", "hi"],
            ["im", "+messages-send", "--user-id", OWNER, "-a", "user", "--text", "hi"],
            ["im", "+messages-send", "--user-id", OWNER, "--as", "bot", "--file", "./secret.pdf"],
            ["im", "+messages-send", "--user-id", OWNER, "--as", "bot", "--file=./secret.pdf"],
            ["im", "+messages-send", "--user-id", OWNER, "--as", "bot", "--image", "./shot.png"],
            ["im", "+messages-send", "--profile", "work", "--user-id", OWNER, "--as", "bot", "--text", "hi"],
            ["im", "+messages-send", "--chat-id", "oc_other_group", "--as", "bot", "--text", "hi"],
            ["im", "+messages-send", "--user-id", "ou_other_person", "--as", "bot", "--text", "hi"],
            ["im", "+messages-send", "--", "--file", "./secret.pdf"],
            ["api", "post", "/open-apis/im/v1/messages"],
        ):
            p = subprocess.run(["node", str(wrapper), *bad_args], capture_output=True, text=True, env=env_desk, timeout=10, check=False)
            self.assertNotEqual(p.returncode, 0, msg=f"expected block for {bad_args}")
            self.assertIn("wenyuange-gate", p.stderr)

    def test_09_windows_path_case_insensitivity_and_nfkc_keywords(self) -> None:
        cfg_win = fab.BridgeConfig(
            owner_open_id=OWNER,
            private_paths=["C:\\Users\\Demo\\Documents\\Private"],
            private_keywords=["[#private]"],
        )
        cls = fab.PrivacyClassifier(cfg_win)
        self.assertTrue(cls._path_is_private("file:///c:/users/demo/documents/private/ledger.xlsx"))
        self.assertTrue(cls.has_private_skip("［＃ｐｒｉｖａｔｅ］\u200b测试"))
        self.assertLessEqual(len(fab.safe_idemp_key("cpbub", "om_" + "a" * 80)), 48)

    def test_10_multi_agent_cli_adapter_and_quote_continuation(self) -> None:
        feishu = FakeFeishu()
        # Disabled by default -> fail closed cleanly
        r_dis = fab.handle_inbound_event(
            cfg=self.cfg,
            store=self.store,
            event={"chat_type": "p2p", "sender_type": "user", "sender_id": OWNER, "message_id": "om_codex_0", "msg_type": "text", "content": '{"text":"#codex 帮我检查单测"}'},
            feishu=feishu,
        )
        self.assertFalse(r_dis["ok"])
        self.assertEqual(r_dis["status"], "AGENT_DISABLED")

        # Enable codex adapter -> `#codex` runs CLI, emits card + `<copy_block>` bubble, and quoting continues on codex!
        self.cfg.agents["codex"] = {"enabled": True, "bin": "codex", "default_cwd": self.pub_ws}
        seen_cmds: list[list[str]] = []

        def fake_cli(cmd: list[str], cwd: str) -> tuple[int, str, str]:
            seen_cmds.append(cmd)
            return 0, "检查完毕，一切正常。\n\n<copy_block>\npytest -q\n</copy_block>", ""

        r_ok = fab.handle_inbound_event(
            cfg=self.cfg,
            store=self.store,
            event={"chat_type": "p2p", "sender_type": "user", "sender_id": OWNER, "message_id": "om_codex_1", "msg_type": "text", "content": '{"text":"#codex 帮我检查单测"}'},
            feishu=feishu,
            cli_runner=fake_cli,
        )
        self.assertTrue(r_ok["ok"])
        self.assertEqual(r_ok["agent"], "codex")
        self.assertEqual(len(r_ok["bubble_message_ids"]), 1)
        card_mid = r_ok["card_message_id"]
        bub_mid = r_ok["bubble_message_ids"][0]

        # Quoting the short bubble routes back to codex with prior context!
        r_cont = fab.handle_inbound_event(
            cfg=self.cfg,
            store=self.store,
            event={"chat_type": "p2p", "sender_type": "user", "sender_id": OWNER, "message_id": "om_codex_2", "reply_to": bub_mid, "msg_type": "text", "content": '{"text":"再补一个边界用例"}'},
            feishu=feishu,
            cli_runner=fake_cli,
        )
        self.assertTrue(r_cont["ok"])
        self.assertEqual(r_cont["agent"], "codex")
        self.assertEqual(len(seen_cmds), 2)
        self.assertIn("<prior_context>", seen_cmds[1][-1])
        self.assertNotEqual(card_mid, r_cont["card_message_id"])


if __name__ == "__main__":
    unittest.main()
