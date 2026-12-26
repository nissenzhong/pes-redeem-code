# -*- coding: utf-8 -*-
"""离线逻辑测试：不连接、不操作微信。运行：.venv\\Scripts\\python.exe test_logic.py"""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pes_redeem as p  # noqa: E402


class LogicTests(unittest.TestCase):
    def test_parse_dedupe_and_comments(self):
        lines = ["ABCD1234EFGH", "# note", "WXYZ5678IJKL # tail", "ABCD1234EFGH", "中文码", "x"]
        valid, invalid = p.parse_codes(lines)
        self.assertEqual(valid, ["ABCD1234EFGH", "WXYZ5678IJKL"])
        self.assertEqual(invalid, ["中文码", "x"])

    def test_code_case_is_preserved(self):
        valid, _ = p.parse_codes(["ABCD_123-XY"])
        self.assertEqual(valid, ["ABCD_123-XY"])
        # Lowercase prose fragments are never mistaken for codes.
        valid, _ = p.parse_codes(["skzqlbm"])
        self.assertEqual(valid, [])

    def test_letters_only_uppercase_code_is_recognized(self):
        # Real codes are not always alphanumeric: an 11-letter ALL-CAPS code
        # without any digit is still a gift code and must not be dropped.
        valid, invalid = p.parse_codes(["LETTERSCODE"])
        self.assertEqual(valid, ["LETTERSCODE"])
        self.assertEqual(invalid, [])

    def test_copied_post_mixing_digit_and_letters_only_codes(self):
        raw = ("今天两个兑换码\n"
               "MIXED4CODE7X\n"
               "ALPHAONLYCPX\n"
               "该内容作者为大众评球用户：c罗本罗\n")
        codes, invalid = p.parse_codes([raw])
        self.assertEqual(codes, ["MIXED4CODE7X", "ALPHAONLYCPX"])
        self.assertNotIn("今天两个兑换码", codes)
        self.assertNotIn("该内容作者为大众评球用户", codes)

    def test_uppercase_english_prose_is_not_a_code(self):
        for word in ("OFFICIAL", "DOWNLOAD", "FOLLOW", "WECHAT"):
            valid, _ = p.parse_codes([word])
            self.assertEqual(valid, [], word)

    def test_inline_letters_only_code_next_to_chinese(self):
        codes, _ = p.parse_codes(["最新兑换码：ALPHAONLYCPX，速领"])
        self.assertEqual(codes, ["ALPHAONLYCPX"])

    def test_forwarded_post_with_title_author_and_latest_marker(self):
        raw = (
            "大师杯 目前五个\n"
            "F6Q1XS5H9YD\n"
            "R3T8YV1NC6D\n"
            "W5H0ZJ2F7SA\n"
            "B9P4LM6XQ1E\n"
            "N2C7VK8T3UR 最新\n"
            "该内容作者为大众评球用户：c罗本罗\n\n"
            "我一般情况下只会发这个东西。你自己去做优化。"
        )
        codes, ignored = p.parse_codes([raw])
        self.assertEqual(codes, ["F6Q1XS5H9YD", "R3T8YV1NC6D", "W5H0ZJ2F7SA", "B9P4LM6XQ1E", "N2C7VK8T3UR"])
        self.assertNotIn("最新", codes)
        self.assertNotIn("c罗本罗", codes)
        self.assertIn("最新", ignored)

    def test_copied_post_duplicate_and_inline_label(self):
        raw = "第一弹：ABCD1234EFGH\n【ABCD1234EFGH】\n今晚 12:30 更新，兑换码 WXYZ12345AB 和 PES2026"
        codes, _ = p.parse_codes([raw])
        self.assertEqual(codes, ["ABCD1234EFGH", "WXYZ12345AB"])

    def test_new_messages_with_truncated_history(self):
        before = ["old", "please", "请输入兑换码:"]
        after = ["请输入兑换码:", "TESTCODE1234", "兑换成功，请前往游戏内-【礼物盒】领取奖励"]
        self.assertEqual(
            p.new_messages(before, after),
            ["TESTCODE1234", "兑换成功，请前往游戏内-【礼物盒】领取奖励"],
        )

    def test_new_messages_without_scroll(self):
        before = ["old", "请输入兑换码:"]
        after = before + ["TESTCODE1234", "兑换成功，请前往游戏内-【礼物盒】领取奖励"]
        self.assertEqual(
            p.new_messages(before, after),
            ["TESTCODE1234", "兑换成功，请前往游戏内-【礼物盒】领取奖励"],
        )

    def test_success_known_reply(self):
        texts = ["TESTCODE1234", "兑换成功，请前往游戏内-【礼物盒】领取奖励", "请输入兑换码:"]
        self.assertEqual(p.classify(texts, "TESTCODE1234")[0], "success")

    def test_rejected_and_busy(self):
        self.assertEqual(p.classify(["TESTCODE1234", "无效的兑换码"], "TESTCODE1234")[0], "rejected")
        self.assertEqual(p.classify(["TESTCODE1234", "系统繁忙，请稍后再试"], "TESTCODE1234")[0], "busy")
        self.assertEqual(p.classify(["TESTCODE1234", "兑换已过期"], "TESTCODE1234")[0], "rejected")

    def test_only_echo_or_prompt_is_not_result(self):
        self.assertIsNone(p.classify(["TESTCODE1234", "请输入兑换码:"], "TESTCODE1234"))
        self.assertIsNone(p.classify([], "TESTCODE1234"))

    def test_unknown_text_is_not_success(self):
        status, reply = p.classify(["TESTCODE1234", "正在查询"], "TESTCODE1234")
        self.assertEqual(status, "unknown")
        self.assertIn("正在查询", reply)

    def test_journal_dedupes_previous_success_per_account(self):
        old_logs, old_progress = p.LOGS, p.PROGRESS
        with tempfile.TemporaryDirectory() as td:
            try:
                p.LOGS = Path(td)
                p.PROGRESS = p.LOGS / "progress.json"
                journal = {}
                p.record_progress(journal, "A", "CODE1111", "success", "ok")
                self.assertEqual(journal["accounts"]["A"]["CODE1111"]["status"], "success")
                self.assertIn("CODE1111", p.load_progress()["accounts"]["A"])
                # A damaged journal is moved aside, not overwritten; nothing gets resent.
                p.PROGRESS.write_text("{broken", encoding="utf-8")
                self.assertEqual(p.load_progress(), {"version": 1, "accounts": {}})
                self.assertEqual(len(list(p.LOGS.glob("progress-damaged-*.json"))), 1)
            finally:
                p.LOGS, p.PROGRESS = old_logs, old_progress

    def test_log_is_csv_and_never_a_chat_transcript(self):
        old = p.LOGS
        with tempfile.TemporaryDirectory() as td:
            try:
                p.LOGS = Path(td)
                p.LOGFILE = p.LOGS / "redeem-log.csv"
                p.append_log("A", "TESTCODE1234", "rejected", "无效的兑换码")
                text = p.LOGFILE.read_text(encoding="utf-8-sig")
                self.assertIn("TESTCODE1234", text)
                self.assertIn("rejected", text)
                self.assertNotIn("取景", text)
            finally:
                p.LOGS = old


class _FakeRect:
    left = 0
    top = 0
    right = 300
    bottom = 40


class _FakeEdit:
    """A minimal stand-in for the WeChat chat input control, only for offline tests."""

    ControlTypeName = "EditControl"
    BoundingRectangle = _FakeRect()

    def __init__(self, value="", enabled=True):
        self.value = value
        self.IsEnabled = enabled
        self.clicked = 0
        self.focused = 0

    def GetValuePattern(self):
        return SimpleNamespace(Value=self.value)

    def Click(self, simulateMove=False):
        self.clicked += 1

    def SetFocus(self):
        self.focused += 1
        return True


class FlowTests(unittest.TestCase):
    """Drive redeem_one with fake Win32/UIA pieces; no real window or keyboard is used."""

    def setUp(self):
        self.saved = {name: getattr(p, name) for name in (
            "focus_window", "foreground_is", "get_input", "read_bubbles", "win32api", "auto", "time",
            "get_clipboard_text", "set_clipboard_text",
        )}
        self.old_logs, self.old_progress = p.LOGS, p.PROGRESS
        self.td = tempfile.TemporaryDirectory()
        p.LOGS = Path(self.td.name)
        p.PROGRESS = p.LOGS / "progress.json"
        p.LOGFILE = p.LOGS / "redeem-log.csv"
        self.edit = _FakeEdit()
        self.bubbles = ["请输入兑换码:"]
        # Direct redeem_one tests start with an already-armed prompt; tests of the
        # trigger path reset this to False.
        self.armed = True
        self.trigger_sent = 0
        self.trigger_reply = "请输入兑换码:"
        self.events = []
        self.fake_auto = SimpleNamespace(SendKeys=self._send_keys)
        self.fake_api = SimpleNamespace(SetCursorPos=lambda pos: None)
        self.clipboard = None
        p.get_clipboard_text = lambda: self.clipboard
        p.set_clipboard_text = lambda value: setattr(self, "clipboard", value)
        self.fake_time = SimpleNamespace(
            sleep=lambda seconds: None,
            monotonic=time.monotonic,
            time=time.time,
            strftime=time.strftime,
        )
        p.focus_window = lambda chat, *a, **k: True
        p.foreground_is = lambda chat: True
        p.get_input = lambda chat: self.edit
        p.read_bubbles = lambda chat: list(self.bubbles)
        p.win32api = self.fake_api
        p.auto = self.fake_auto
        p.time = self.fake_time
        self.journal = {"version": 1, "accounts": {}}

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(p, name, value)
        p.LOGS, p.PROGRESS = self.old_logs, self.old_progress
        self.td.cleanup()

    def _send_keys(self, text, **kwargs):
        self.events.append(text)
        if text == "{Enter}":
            code = self.edit.value
            self.edit.value = ""
            if code == p.REDEEM_TRIGGER:
                # Real bot: “兑换码” gets a fresh prompt; other text without an
                # armed prompt gets no reply at all.
                self.trigger_sent += 1
                self.armed = True
                self.bubbles.append(code)
                if self.trigger_reply is not None:
                    self.bubbles.append(self.trigger_reply)
            elif self.armed:
                self.armed = False
                self.bubbles.extend([code, self.reply(code)])
            else:
                self.bubbles.append(code)   # echo only, no bot reply
        elif text == "{Ctrl}a{Delete}":
            self.edit.value = ""
        elif text == "{Ctrl}v":
            self.edit.value += self.clipboard or ""
        elif text.startswith("{"):
            return
        else:
            self.edit.value += text

    def reply(self, code):
        return "无效的兑换码"

    def test_two_codes_sent_one_after_another_and_logged(self):
        self.reply = lambda code: "兑换成功，请前往游戏内-【礼物盒】领取奖励" if code == "SECOND2345" else "无效的兑换码"
        self.armed = False
        self._run_pair()
        self.assertEqual(self.journal["accounts"]["A"]["TESTFAKE1234"]["status"], "rejected")
        self.assertEqual(self.journal["accounts"]["A"]["SECOND2345"]["status"], "success")
        # Two triggers (“兑换码”) + two real codes = four Enters.
        self.assertEqual(self.events.count("{Enter}"), 4)
        self.assertEqual(self.edit.value, "")
        log = p.LOGFILE.read_text(encoding="utf-8-sig")
        self.assertIn("SECOND2345", log)

    def _run_pair(self):
        for code in ("TESTFAKE1234", "SECOND2345"):
            p.send_trigger_and_wait(object(), emit=lambda message: None, cancel=None)
            status, reply, _ = p.redeem_one(object(), code, self.journal, "A", 0.3)
        return status, reply

    def test_each_code_gets_its_own_trigger_word_and_only_trigger_word(self):
        self.reply = lambda code: "兑换成功，请前往游戏内-【礼物盒】领取奖励"
        status, reply = self._run_pair()
        self.assertEqual(status, "success")
        self.assertEqual(self.trigger_sent, 2)
        self.assertEqual(self.events.count("{Enter}"), 4)
        plain_inputs = []
        for ev in self.events:
            if ev.startswith("{"):
                continue
            plain_inputs.append(ev)
        self.assertEqual(sorted(plain_inputs), sorted([p.REDEEM_TRIGGER, p.REDEEM_TRIGGER, "TESTFAKE1234", "SECOND2345"]))
        self.assertEqual(self.journal["accounts"]["A"]["SECOND2345"]["status"], "success")

    def test_no_trigger_reply_stops_without_sending_code(self):
        self.trigger_reply = None
        with self.assertRaises(p.StopBatch):
            p.send_trigger_and_wait(object(), timeout=0.2, cancel=None)
        self.assertEqual(self.trigger_sent, 1)
        self.assertEqual(self.events.count("{Enter}"), 1)
        self.assertEqual(self.edit.value, "")
        self.assertEqual(self.bubbles[-1], p.REDEEM_TRIGGER)

    def test_other_reply_to_trigger_stops_without_sending_code(self):
        self.trigger_reply = "系统繁忙，请稍后再试"
        with self.assertRaises(p.StopBatch):
            p.send_trigger_and_wait(object(), timeout=0.3, cancel=None)
        self.assertEqual(self.events.count("{Enter}"), 1)
        self.assertEqual(self.edit.value, "")

    def test_existing_draft_prevents_even_trigger(self):
        self.edit.value = "我自己的草稿"
        with self.assertRaises(p.StopBatch):
            p.send_trigger_and_wait(object(), timeout=0.2, cancel=None)
        self.assertEqual(self.events, [])
        self.assertEqual(self.edit.value, "我自己的草稿")

    def test_trigger_detection_uses_only_new_messages_not_old_prompt(self):
        # Before sending there is already a prompt in history. If bot stays silent,
        # send_trigger must time out rather than mistaking the old prompt for a reply.
        self.trigger_reply = None
        self.bubbles = ["请输入兑换码:", "OLDCODE12345", "您已经使用过兑换码！"]
        with self.assertRaises(p.StopBatch):
            p.send_trigger_and_wait(object(), timeout=0.2, cancel=None)
        self.assertEqual(self.edit.value, "")
        self.assertEqual(len([e for e in self.events if e == "{Enter}"]), 1)

    def test_existing_draft_is_never_cleared_or_sent(self):
        self.edit.value = "我自己的草稿"
        with self.assertRaises(p.StopBatch):
            p.redeem_one(object(), "TESTFAKE1234", self.journal, "A", 0.2)
        self.assertEqual(self.edit.value, "我自己的草稿")
        self.assertEqual(self.events, [])

    def test_disabled_input_stops_before_typing(self):
        self.edit.IsEnabled = False
        with self.assertRaises(p.StopBatch):
            p.redeem_one(object(), "TESTFAKE1234", self.journal, "A", 0.2)
        self.assertEqual(self.events, [])
        self.assertEqual(self.journal["accounts"], {})

    def test_typed_mismatch_never_presses_enter(self):
        def broken(text, **kw):
            self.events.append(text)
            if text == "{Ctrl}a{Delete}":
                self.edit.value = ""
            elif text == "{Ctrl}v":
                self.edit.value = (self.clipboard or "")[:-1]
            elif text.startswith("{"):
                pass
            else:
                self.edit.value = text[:-1]   # simulate a dropped character
        p.auto.SendKeys = broken
        with self.assertRaises(p.StopBatch):
            p.redeem_one(object(), "TESTFAKE1234", self.journal, "A", 0.2)
        self.assertNotIn("{Enter}", self.events)
        self.assertEqual(self.edit.value, "")
        self.assertNotIn("TESTFAKE1234", self.journal["accounts"].get("A", {}))

    def test_timeout_is_unknown_and_not_retried(self):
        def silent(text, **kw):
            self.events.append(text)
            if not text.startswith("{"):
                self.edit.value = text
            elif text == "{Ctrl}a{Delete}":
                self.edit.value = ""
            elif text == "{Enter}":
                self.bubbles.append(self.edit.value)   # echo only; bot never replies
                self.edit.value = ""
        p.auto.SendKeys = silent
        status, reply, proceed = p.redeem_one(object(), "TESTFAKE1234", self.journal, "A", 0.2)
        self.assertEqual(status, "unknown")
        self.assertFalse(proceed)
        self.assertEqual(self.events.count("{Enter}"), 1)
        self.assertEqual(self.journal["accounts"]["A"]["TESTFAKE1234"]["status"], "unknown")
        log = p.LOGFILE.read_text(encoding="utf-8-sig")
        self.assertIn("unknown", log)

    def test_busy_pauses_without_retry(self):
        self.reply = lambda code: "系统繁忙，请稍后再试"
        status, reply, proceed = p.redeem_one(object(), "TESTFAKE1234", self.journal, "A", 0.2)
        self.assertEqual(status, "busy")
        self.assertFalse(proceed)
        self.assertEqual(self.events.count("{Enter}"), 1)

    def test_success_does_not_assume_same_prompt_covers_next_code(self):
        # Updated WeChat 4.2 keeps input open but the bot only replies to one code per
        # 礼包兑换 click; the outer loop must re-arm the menu explicitly.
        self.reply = lambda code: "兑换成功，请前往游戏内-【礼物盒】领取奖励"
        status, reply, proceed = p.redeem_one(object(), "TESTFAKE1234", self.journal, "A", 0.2)
        self.assertEqual(status, "success")
        self.assertFalse(proceed)

    def test_already_used_reply_is_rejected(self):
        self.reply = lambda code: "您已经使用过兑换码！"
        status, reply, proceed = p.redeem_one(object(), "TESTFAKE1234", self.journal, "A", 0.2)
        self.assertEqual(status, "rejected")
        self.assertFalse(proceed)
        self.assertEqual(self.journal["accounts"]["A"]["TESTFAKE1234"]["status"], "rejected")


if __name__ == "__main__":
    unittest.main(verbosity=2)
