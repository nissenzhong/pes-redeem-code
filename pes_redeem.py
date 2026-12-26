# -*- coding: utf-8 -*-
"""实况足球官方公众号 · 礼包码逐个兑换脚本（Windows 桌面版微信）。

工作方式：通过 Windows UI Automation 读取微信窗口、操作当前已登录的微信。
不是网易官方 API，也不读取/破解微信数据库，不绕过微信登录。
发送前必须同时确认：会话是「实况足球」官方公众号的独立聊天窗口、输入框存在且为空、
对话框正在提示「请输入兑换码」。发送后只读回复，不重复发送结果不明的码。
"""
from __future__ import annotations

import argparse
import csv
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import threading
import sys
import time
import traceback

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

try:
    import win32api
    import win32clipboard
    import win32con
    import win32gui
    import win32process
    import uiautomation as auto
except ImportError as exc:
    print("缺少运行依赖：%s\n请先运行 setup.bat 安装依赖。" % exc)
    raise SystemExit(2)

# uiautomation 默认会在当前目录写一个很大的 @AutomationLog.txt；程序不需要它。
try:
    auto.Logger.SetLogFile("")
except Exception:
    pass

# uiautomation 在进程内缓存 COM/UIA 对象；COM 对象属于第一次初始化它的
# 线程。GUI 用后台工作线程操作微信，所以每次进入 worker 都换一个只属于
# 该线程的客户端，不把主线程（Tk）里的 UIA 对象跨线程复用。
_UIA_STATE = threading.local()


def init_automation_thread() -> None:
    """在操作微信的线程开头调用。可重复调用；不触碰微信窗口。"""
    if getattr(_UIA_STATE, "ready", False):
        return
    auto.Logger.SetLogFile("")
    _UIA_STATE.context = auto.UIAutomationInitializerInThread()
    # Fresh per-thread client even if something imported/initialized UIA before.
    try:
        impl = sys.modules.get("uiautomation.uiautomation")
        if impl is not None and hasattr(impl, "_AutomationClient"):
            impl._AutomationClient._instance = None
    except Exception:
        pass
    _UIA_STATE.ready = True


def _enable_dpi_awareness() -> None:
    """让 UIA 返回的屏幕坐标与实际鼠标坐标一致（否则缩放窗口时点击会错位）。"""
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


_enable_dpi_awareness()


def close_automation_thread() -> None:
    """工作线程结束前的可选清理（不关闭微信）。"""
    try:
        impl = sys.modules.get("uiautomation.uiautomation")
        if impl is not None and hasattr(impl, "_AutomationClient"):
            impl._AutomationClient._instance = None
    except Exception:
        pass
    ctx = getattr(_UIA_STATE, "context", None)
    if ctx is not None:
        try:
            ctx.Uninitialize()
        except Exception:
            pass
    _UIA_STATE.context = None
    _UIA_STATE.ready = False


# 打包为单文件 exe 后 __file__ 位于 PyInstaller 的临时解包目录，不能被当作
# 数据目录（退出即清空）。冻结运行时日志、进度和上次输入都放在 exe 同级目录。
if getattr(sys, "frozen", False):
    HERE = Path(sys.executable).resolve().parent
else:
    HERE = Path(__file__).resolve().parent
LOGS = HERE / "logs"
LOGFILE = LOGS / "redeem-log.csv"
PROGRESS = LOGS / "progress.json"
TARGET_NAME = "实况足球"
PROMPT_TEXT = "请输入兑换码"
SUCCESS_TEXT = "兑换成功"
REDEEM_TRIGGER = "兑换码"
TRIGGER_TIMEOUT = 12.0
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
NO_WECHAT_MESSAGE = (
    "请把电脑版微信打开到桌面主界面（不要最小化或收在托盘里），再点「开始批量兑换」。"
    "脚本只使用你已经打开的微信，不会自己启动微信、唤醒托盘或登录新账号。"
)


def say(text: str = "") -> None:
    # pythonw (the GUI launcher) has no console streams; output is optional there.
    try:
        if sys.stdout is not None:
            print(text, flush=True)
    except Exception:
        pass


def now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def user32():
    return ctypes.windll.user32


def native_class(hwnd: int) -> str:
    """Win32 window class, safe to call from any thread without COM/UI Automation."""
    try:
        return win32gui.GetClassName(int(hwnd)) or ""
    except Exception:
        return ""


def window_class(hwnd: int) -> str:
    """兼容旧调用：只用 Win32 类名，不在查找阶段调用 UI Automation。

    UI Automation 的 COM 对象只能在调用它的线程创建和使用（GUI 工作线程会
    在开始前单独初始化）。窗口发现必须纯 Win32，否则工作线程里会误判为
    “微信没有打开”，旧版本因此额外启动了一个登录窗口。
    """
    return native_class(hwnd)


def window_title(hwnd: int) -> str:
    try:
        return win32gui.GetWindowText(int(hwnd)) or ""
    except Exception:
        return ""


def enum_top_windows() -> list[int]:
    handles: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        handles.append(int(hwnd))
        return True

    user32().EnumWindows(callback, 0)
    return handles


def is_weixin_hwnd(hwnd: int) -> bool:
    """Limit window discovery to the logged-in Weixin process."""
    try:
        _thread, pid = win32process.GetWindowThreadProcessId(hwnd)
        if not pid:
            return False
        # PROCESS_QUERY_LIMITED_INFORMATION
        handle = win32api.OpenProcess(0x1000, False, pid)
        try:
            path = win32process.GetModuleFileNameEx(handle, 0)
        finally:
            win32api.CloseHandle(handle)
        return Path(path).name.lower() == "weixin.exe"
    except Exception:
        return False


def visible_weixin_windows() -> list[tuple[int, str, str]]:
    result = []
    for h in enum_top_windows():
        if not win32gui.IsWindowVisible(h):
            continue
        if is_weixin_hwnd(h):
            result.append((h, native_class(h), window_title(h)))
    return result


def find_main_window() -> int | None:
    # 只把用户真正打开到桌面主界面的微信当作可用：最小化/收进托盘
    # （IsWindowVisible=False 或 IsIconic=True）不算“已经打开”，绝不自行唤醒它。
    candidates = []
    for h in enum_top_windows():
        if not win32gui.IsWindowVisible(h) or win32gui.IsIconic(h):
            continue
        if window_title(h) == "微信" and is_weixin_hwnd(h):
            candidates.append(h)
    return candidates[0] if candidates else None


def is_chat_single(hwnd: int) -> bool:
    return window_title(hwnd) == TARGET_NAME and is_weixin_hwnd(hwnd)


def is_main_window(hwnd: int) -> bool:
    return window_title(hwnd) == "微信" and is_weixin_hwnd(hwnd)


def find_chat_window() -> int | None:
    """Find a pop-out official-account chat window, if the user uses one."""
    for h in enum_top_windows():
        if not win32gui.IsWindowVisible(h):
            continue
        if window_title(h) == TARGET_NAME and is_weixin_hwnd(h):
            return h
    return None


def dd_issue(kind: str, hwnd: int) -> None:
    """Tell the foreground WeChat window to take our mouse/cursor input.

    WeChat's custom controls sometimes ignore injected clicks unless the
    window owns the cursor. This is the documented Win32 handshake, not a
    substitute for checking the actual selected account before typing.
    """
    if kind not in ("mousemove", "lbutton"):
        return
    try:
        fn = user32().SendMessageTimeoutW
        fn.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                       wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
        fn.restype = ctypes.c_ssize_t
        arg = hwnd | (2 << 30)
        result = ctypes.c_size_t()
        # SMTO_NORMAL, short timeout so a busy WeChat cannot freeze the script.
        fn(hwnd, 0x053, 0, arg, 0x0000, 600, ctypes.byref(result))
    except Exception:
        pass


def click_at(hwnd: int, x: int, y: int) -> None:
    """Move/click at screen coordinates with WeChat's custom-title-bar handshake."""
    dd_issue("mousemove", hwnd)
    win32api.SetCursorPos((int(x), int(y)))
    time.sleep(0.10)
    dd_issue("lbutton", hwnd)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.12)


def click_center(hwnd: int, control) -> None:
    r = control.BoundingRectangle
    click_at(hwnd, (r.left + r.right) // 2, (r.top + r.bottom) // 2)


def focus_window(hwnd: int, wait: float = 0.45) -> bool:
    """Bring a Weixin window to foreground. Desktop must be unlocked and interactive."""
    u32 = user32()
    try:
        if win32gui.IsIconic(hwnd) or not win32gui.IsWindowVisible(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
    except Exception:
        pass
    time.sleep(0.15)
    if u32.GetForegroundWindow() != hwnd:
        try:
            u32.BringWindowToTop(hwnd)
            u32.SetForegroundWindow(hwnd)
        except Exception:
            pass
    if u32.GetForegroundWindow() != hwnd:
        # SetForegroundWindow may be refused when another process owns the foreground.
        # An explicit launch by the user normally has permission; as fallback attach
        # input queues and retry, without sending any text to other apps.
        try:
            fg = u32.GetForegroundWindow()
            current_tid = ctypes.windll.kernel32.GetCurrentThreadId()
            fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            target_tid = u32.GetWindowThreadProcessId(hwnd, None)
            attached = []
            for tid in (fg_tid, target_tid):
                if tid and tid != current_tid and u32.AttachThreadInput(current_tid, tid, True):
                    attached.append(tid)
            try:
                u32.BringWindowToTop(hwnd)
                u32.ShowWindow(hwnd, win32con.SW_RESTORE)
                u32.SetForegroundWindow(hwnd)
                try:
                    u32.SetActiveWindow(hwnd)
                except Exception:
                    pass
            finally:
                for tid in attached:
                    u32.AttachThreadInput(current_tid, tid, False)
        except Exception:
            pass
    if u32.GetForegroundWindow() != hwnd:
        # Windows foreground lock can still refuse SetForegroundWindow when this
        # background worker does not own the foreground. A real mouse click on
        # the target window's title bar is a legitimate user-gesture handoff;
        # it never sends keyboard text to another app.
        try:
            rects = win32gui.GetWindowRect(hwnd)
            if rects and rects[2] > rects[0] + 80 and rects[3] > rects[1] + 30:
                win32api.SetCursorPos((int(rects[0] + 120), int(rects[1] + 16)))
                time.sleep(0.08)
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                time.sleep(0.05)
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        except Exception:
            pass
    time.sleep(wait)
    return u32.GetForegroundWindow() == hwnd


def foreground_is(hwnd: int) -> bool:
    return user32().GetForegroundWindow() == hwnd


def walk(root):
    """Yield every descendant control of a uiautomation control."""
    try:
        for child in root.GetChildren():
            yield child
            yield from walk(child)
    except Exception:
        return


def find_controls(root, *, name=None, cls=None, aid=None):
    found = []
    for c in walk(root):
        try:
            if name is not None and c.Name != name:
                continue
            if cls is not None and c.ClassName != cls:
                continue
            if aid is not None and c.AutomationId != aid:
                continue
            found.append(c)
        except Exception:
            continue
    return found


def get_clipboard_text() -> str | None:
    try:
        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            return None
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        return None


def set_clipboard_text(text: str) -> None:
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def wait_for(predicate, timeout: float, interval: float = 0.25):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = predicate()
            if last:
                return last
        except Exception:
            pass
        time.sleep(interval)
    try:
        return predicate()
    except Exception:
        return last


class StopBatch(Exception):
    pass


class CancelledBeforeSend(Exception):
    """The user stopped before Enter was pressed; no message was sent."""


def ensure_wechat() -> int:
    """只查找已登录的微信；绝不启动第二个微信或弹出新登录界面。"""
    main = find_main_window()
    if main is None:
        raise StopBatch(NO_WECHAT_MESSAGE)
    return main


def _weixin_family_processes() -> set[int]:
    """当前登录微信主进程及它的内置浏览器进程（WeChatAppEx）。"""
    pids: set[int] = set()
    for h in enum_top_windows():
        if not win32gui.IsWindowVisible(h) or not window_title(h):
            continue
        try:
            _t, pid = win32process.GetWindowThreadProcessId(h)
            if not pid or pid in pids:
                continue
            handle = win32api.OpenProcess(0x1000, False, pid)
            try:
                path = win32process.GetModuleFileNameEx(handle, 0)
            finally:
                win32api.CloseHandle(handle)
            name = Path(path).name.lower()
            if name in ("weixin.exe", "wechatappex.exe"):
                pids.add(pid)
        except Exception:
            continue
    return pids


def _find_button(root, wanted: str):
    for c in walk(root):
        try:
            if c.ControlTypeName == "ButtonControl" and (c.Name or "").strip() == wanted:
                return c
        except Exception:
            continue
    return None


def open_official_chat(emit=None) -> int:
    """打开《实况足球》官方公众号的聊天窗口。

    已登录的微信主窗口开着时绝不另起微信。优先复用已存在的《实况足球》
    独立聊天窗口；否则在当前主窗口内走「通讯录」→搜索→《实况足球》公众号
    主页→「私信」。全程用鼠标/UIA，不依赖 Ctrl+F，也不需要先手工打开会话。
    """
    log = emit or say
    chat = find_chat_window()
    if chat:
        log("已找到《实况足球》公众号会话窗口，直接使用（不新开微信）。")
        if not focus_window(chat):
            raise StopBatch("《实况足球》会话窗口无法切到前台，请先手动点击该窗口后再运行。")
        return chat

    main = find_main_window()
    if main is None:
        raise StopBatch(NO_WECHAT_MESSAGE)
    log("已正常检测到正在登录的微信主窗口（不会启动新微信）。正在从「通讯录」打开《实况足球》公众号…")
    if not focus_window(main):
        fg = user32().GetForegroundWindow()
        raise StopBatch("微信主窗口未能切到前台（当前前台：%s）。请直接点击已打开的微信窗口后重试。不会新开或登录微信。" % (window_title(fg) or "其他窗口"))

    root = auto.ControlFromHandle(main)

    def main_tree_ready():
        r = auto.ControlFromHandle(main)
        if r is None:
            return None
        try:
            # 只读主界面：等到左侧「通讯录」按钮可被 UI Automation 读到。
            return 1 if _find_button(r, "通讯录") is not None else None
        except Exception:
            return None

    if not wait_for(main_tree_ready, 4, 0.25):
        raise StopBatch("微信窗口虽然显示着，但暂时读不到主界面控件。请确认微信已正常停在主界面（没被弹窗遮挡），再点「开始批量兑换」；不会启动或重新登录微信。")

    # 1) 点左侧「通讯录」
    contacts_tab = _find_button(root, "通讯录")
    if contacts_tab is None:
        raise StopBatch("已打开微信，但找不到左侧「通讯录」入口。请把微信切到主界面并保持窗口可见后重试（不会重登微信）。")
    log("  ① 打开「通讯录」…")
    click_center(main, contacts_tab)

    def contact_search_edit():
        r = auto.ControlFromHandle(main)
        if r is None:
            return None
        for c in walk(r):
            try:
                if c.ControlTypeName == "EditControl" and c.ClassName == "mmui::XValidatorTextEdit":
                    return c
            except Exception:
                continue
        return None

    edit = wait_for(contact_search_edit, 6, 0.3)
    if edit is None:
        raise StopBatch("没有看到通讯录的搜索框。请确认微信已登录并正常显示主界面后重试。")

    # 2) 在通讯录搜索框里输入「实况足球」（只验证读回值，不向别人发送）
    try:
        er = edit.BoundingRectangle
        win32api.SetCursorPos(((er.left + er.right) // 2, (er.top + er.bottom) // 2))
        time.sleep(0.12)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.04)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.25)
        # 通讯录搜索框里可能留着上次的词；先清空再输入。
        try:
            if edit.GetValuePattern().Value:
                auto.SendKeys("{Ctrl}a", waitTime=0.1)
                auto.SendKeys("{Delete}", waitTime=0.1)
                time.sleep(0.1)
        except Exception:
            pass
        saved_clip = get_clipboard_text()
        use_clip = saved_clip is not None
        try:
            if use_clip:
                set_clipboard_text(TARGET_NAME)
                time.sleep(0.1)
                auto.SendKeys("{Ctrl}v", waitTime=0.2)
            else:
                auto.SendKeys(TARGET_NAME, interval=0.04, waitTime=0.2, charMode=True)
        finally:
            if use_clip and saved_clip is not None:
                try:
                    set_clipboard_text(saved_clip)
                except Exception:
                    pass
        time.sleep(0.3)
        typed = edit.GetValuePattern().Value
        if typed != TARGET_NAME:
            raise StopBatch("通讯录搜索框里的文字不是「%s」（读到 %r），已停止，没有发送任何东西。" % (TARGET_NAME, typed))
    except StopBatch:
        raise
    except Exception as exc:
        raise StopBatch("在通讯录搜索框输入「%s」失败：%s。没有发送任何东西。" % (TARGET_NAME, exc))
    log("  ② 在通讯录中搜索「实况足球」…")

    # 3) 只选名称完全等于“实况足球”的公众号账号结果，不选聊天记录/群/同名近似号。
    def exact_account_result():
        r = auto.ControlFromHandle(main)
        if r is None:
            return None
        for c in walk(r):
            try:
                if (c.ControlTypeName == "ListItemControl" and c.ClassName == "mmui::SearchContentCellView"
                        and (c.Name or "").strip() == TARGET_NAME
                        and (c.AutomationId or "").startswith("search_item_")):
                    return c
            except Exception:
                continue
        return None

    target = wait_for(exact_account_result, 8, 0.3)
    if target is None:
        raise StopBatch("当前微信的通讯录里没有搜到名称完全等于《实况足球》的公众号（请确认这个微信已关注该公众号）。没有发送任何东西。")
    log("  ③ 打开《实况足球》公众号主页…")
    click_center(main, target)

    # 4) 在公众号主页上找「私信」按钮。资料页可能内嵌在主窗口，也可能由微信的
    #    内置浏览器窗口承载；只在微信自己的窗口中找。
    def find_private_button():
        family = _weixin_family_processes()
        for h in [main] + [x for x in enum_top_windows() if x != main and win32gui.IsWindowVisible(x) and window_title(x)]:
            try:
                _t, pid = win32process.GetWindowThreadProcessId(h)
                if pid not in family:
                    continue
                r = auto.ControlFromHandle(h)
                if r is None:
                    continue
                b = _find_button(r, "私信")
                if b is not None:
                    return h, b
            except Exception:
                continue
        return None

    found = wait_for(find_private_button, 12, 0.35)
    if not found:
        raise StopBatch("已找到《实况足球》公众号主页，但没有看到「私信」按钮。请确认这个微信已关注并能正常私信该公众号；没有发送任何东西。")
    profile_win, private_btn = found
    log("  ④ 点击「私信」打开会话窗口…")
    try:
        private_btn.GetInvokePattern().Invoke()
    except Exception:
        try:
            click_center(profile_win, private_btn)
        except Exception as exc:
            raise StopBatch("点击《实况足球》主页的「私信」失败：%s。没有发送任何东西。" % exc)
    chat = wait_for(find_chat_window, 12, 0.3)
    if chat is None:
        raise StopBatch("点击「私信」后没有出现《实况足球》聊天窗口（可能微信界面改版）。没有发送任何东西。")
    if not focus_window(chat):
        raise StopBatch("已打开《实况足球》会话窗口，但无法切到前台。请先手动点击该窗口后再试。")
    return chat


def read_bubbles(chat) -> list[str]:
    """读取当前会话可见的文字气泡（不含时间条），按屏幕顺序。"""
    root = auto.ControlFromHandle(chat)
    lists = find_controls(root, aid="chat_message_list")
    if not lists:
        return []
    lst = lists[0]
    out = []
    try:
        for item in lst.GetChildren():
            if item.ClassName == "mmui::ChatTextItemView" and (item.Name or "").strip():
                out.append(item.Name)
    except Exception:
        pass
    return out


def get_input(chat):
    root = auto.ControlFromHandle(chat)
    edits = find_controls(root, aid="chat_input_field")
    if edits:
        e = edits[0]
        try:
            # In Weixin 4.2 the focused input's accessible Name becomes the
            # placeholder “输入长按鼠标 语音输入”; rely on AutomationId + class,
            # not on the display label.
            if e.Exists(0) and e.ControlTypeName == "EditControl" and e.ClassName.startswith("mmui::ChatInputField"):
                return e
        except Exception:
            pass
    return None


def enter_input_mode(chat, timeout: float = 8) -> None:
    """公众号底栏默认是菜单；点右下角「输入」切换为打字状态。"""
    if get_input(chat) is not None:
        return
    root = auto.ControlFromHandle(chat)
    buttons = find_controls(root, cls="mmui::XButton")
    btn = next((b for b in buttons if b.Name == "输入" or b.Name == "发送"), None)
    if btn is None:
        raise StopBatch("当前会话底部没有「输入」按钮，可能不在公众号聊天界面。未发送任何码。")
    if not focus_window(chat):
        raise StopBatch("无法将公众号会话切到前台。未发送任何码。")
    try:
        click_center(chat, btn)
    except Exception as exc:
        raise StopBatch("点击「输入」切换输入状态失败：%s。未发送任何码。" % exc)
    edit = wait_for(lambda: get_input(chat), timeout, 0.3)
    if edit is None:
        raise StopBatch("点击了「输入」但未出现可编辑的聊天输入框。未发送任何码。")


def input_ready(chat, timeout: float = 8.0) -> bool:
    """确认当前聊天输入框可编辑、为空、且会话仍在前台。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ed = get_input(chat)
        if ed is not None and foreground_is(chat):
            try:
                if ed.IsEnabled and ed.GetValuePattern().Value == "":
                    return True
            except Exception:
                pass
        time.sleep(0.2)
    return False


def _prepare_input(chat, text: str):
    """把一个短文本（触发词或兑换码）填入已聚焦的公众号聊天输入框，核验读回值；不按回车。"""
    if not focus_window(chat):
        raise StopBatch("发送前无法把公众号会话切回前台。")
    edit = get_input(chat)
    if edit is None:
        raise StopBatch("没有找到聊天输入框。")
    try:
        current = edit.GetValuePattern().Value
        enabled = edit.IsEnabled
    except Exception as exc:
        raise StopBatch("读取输入框失败：%s" % exc)
    if not enabled:
        raise StopBatch("聊天输入框当前不可编辑。")
    if current:
        raise StopBatch("输入框里已有草稿（不是脚本输入的）。为保护你的内容没有清空它；请自行处理后重试。")

    # Put focus on the real edit control. Never type unless foreground is our verified chat window.
    rect = edit.BoundingRectangle
    win32api.SetCursorPos(((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2))
    time.sleep(0.12)
    try:
        edit.Click(simulateMove=False)
    except Exception:
        pass
    time.sleep(0.15)
    if not foreground_is(chat):
        raise StopBatch("焦点不在《实况足球》会话窗口，已停止，未输入任何内容。")
    try:
        edit.SetFocus()
    except Exception:
        pass
    # 新版微信用 Unicode 键入偶发被输入法吞字；剪贴板粘贴更可靠。保留原有剪贴板文字。
    saved_clip = get_clipboard_text()
    used_clipboard = False
    if saved_clip is not None:
        try:
            set_clipboard_text(text)
            time.sleep(0.08)
            auto.SendKeys("{Ctrl}v", waitTime=0.15)
            used_clipboard = True
        except Exception:
            used_clipboard = False
        finally:
            try:
                set_clipboard_text(saved_clip)
            except Exception:
                pass
    if not used_clipboard:
        auto.SendKeys(text, interval=0.025, waitTime=0.18, charMode=True)
    time.sleep(0.15)
    typed = edit.GetValuePattern().Value
    if typed != text:
        # 只有在仍是本会话前台时才清空刚输入的部分；绝不碰人工草稿。
        try:
            if foreground_is(chat):
                auto.SendKeys("{Ctrl}a{Delete}", waitTime=0.1)
        except Exception:
            pass
        raise StopBatch("输入框校验失败（读到的是 %r，期望 %r）。未按回车。" % (typed, text))
    if not foreground_is(chat):
        raise StopBatch("输入后窗口焦点被抢走，未按回车。请检查输入框是否有残留文字。")
    return edit


def send_trigger_and_wait(chat, emit=None, timeout: float = TRIGGER_TIMEOUT, cancel=None) -> None:
    """发送触发词「兑换码」，等到公众号本次真的回复「请输入兑换码:」。

    实测新版微信/公众号：「兑换码」会触发「请输入兑换码:」提示，但一个提示只受理
    一条码，所以每条码前都要重新发一次触发词。不再点菜单、不再点击弹窗。
    """
    log = emit or say
    if cancel is not None and cancel.is_set():
        raise CancelledBeforeSend()
    if not focus_window(chat):
        raise StopBatch("《实况足球》公众号会话未能切到前台。")
    if get_input(chat) is None:
        enter_input_mode(chat)
    if not input_ready(chat, 6):
        raise StopBatch("聊天输入框未就绪（不可编辑或已有草稿）。未发送触发词。")
    before = read_bubbles(chat)
    edit = _prepare_input(chat, REDEEM_TRIGGER)
    if cancel is not None and cancel.is_set():
        try:
            if foreground_is(chat) and edit.GetValuePattern().Value == REDEEM_TRIGGER:
                auto.SendKeys("{Ctrl}a{Delete}", waitTime=0.1)
        except Exception:
            pass
        raise CancelledBeforeSend()
    auto.SendKeys("{Enter}", waitTime=0.15)
    log("已发送触发词「兑换码」，等待提示…")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cancel is not None and cancel.is_set():
            raise StopBatch("已停止等待兑换提示（触发词已发，未发兑换码）。")
        after = read_bubbles(chat)
        fresh = []
        for t in new_messages(before, after):
            t = t.strip()
            if not t or t == REDEEM_TRIGGER or re.fullmatch(r"\d{1,2}:\d{2}", t):
                continue
            fresh.append(t)
        if any(PROMPT_TEXT in t for t in fresh):
            return
        if fresh:
            raise StopBatch("发送触发词「兑换码」后公众号回复：「%s」。未发送任何兑换码。" % " | ".join(fresh)[:220])
        time.sleep(0.25)
    raise StopBatch("发送触发词「兑换码」后没有等到「请输入兑换码:」提示。未发送任何兑换码。请确认公众号仍会响应「兑换码」这三个字。")


def prompt_ready(chat) -> tuple[bool, str]:
    bubbles = read_bubbles(chat)
    if bubbles and PROMPT_TEXT in bubbles[-1]:
        return True, bubbles[-1]
    return False, bubbles[-1] if bubbles else "（没有读到任何文字消息）"


def wait_for_prompt(chat, timeout: float, label: str) -> bool:
    ok = wait_for(lambda: prompt_ready(chat)[0], timeout, 0.3)
    if not ok:
        last = prompt_ready(chat)[1]
        say("  当前最后一条消息不是兑换提示：%s" % last[:120])
        return False
    return True


def append_log(account: str, code: str, status: str, reply: str) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    new_file = not LOGFILE.exists()
    with LOGFILE.open("a", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        if new_file:
            w.writerow(["时间", "账号批次", "兑换码", "状态", "公众号回复"])
        w.writerow([now_text(), account, code, status, reply])


def load_progress() -> dict:
    try:
        data = json.loads(PROGRESS.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("accounts"), dict):
            return data
    except FileNotFoundError:
        pass
    except Exception:
        # Do not overwrite a damaged journal: that could resend already-attempted codes.
        backup = LOGS / ("progress-damaged-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
        try:
            PROGRESS.replace(backup)
        except Exception:
            pass
    return {"version": 1, "accounts": {}}


def save_progress(data: dict) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    tmp = PROGRESS.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, PROGRESS)


def record_progress(progress: dict, account: str, code: str, status: str, reply: str) -> None:
    bucket = progress.setdefault("accounts", {}).setdefault(account, {})
    bucket[code] = {"status": status, "time": now_text(), "reply": reply}
    save_progress(progress)


def new_messages(before: list[str], after: list[str]) -> list[str]:
    """Use the longest matching overlap to find bubbles appended after sending."""
    max_k = min(len(before), len(after))
    for k in range(max_k, -1, -1):
        if before[len(before) - k:] == after[:k]:
            return after[k:]
    return after


def classify(texts: list[str], code: str) -> tuple[str, str] | None:
    meaningful = []
    for t in texts:
        t = t.strip()
        if not t or t == code or PROMPT_TEXT in t:
            continue
        if re.fullmatch(r"\d{1,2}:\d{2}", t):
            continue
        meaningful.append(t)
    if not meaningful:
        return None
    for t in meaningful:
        if SUCCESS_TEXT in t:
            return "success", t
    for t in meaningful:
        if any(w in t for w in ("繁忙", "频繁", "稍后再试", "稍后重试", "系统忙", "服务器忙", "请稍候")):
            return "busy", t
    for t in meaningful:
        if any(w in t for w in (
            "无效", "过期", "已失效", "失效", "已被使用", "已使用", "已经使用过", "使用过", "已经兑换过", "已被领取", "已领取", "已兑换",
            "不存在", "失败", "未绑定", "未找到", "达上限", "上限", "领完", "抢光", "有误", "不正确",
            "格式错误", "不合法", "已结束", "错误",
        )):
            return "rejected", t
    return "unknown", " | ".join(meaningful)[:500]


def parse_codes(items: list[str]) -> tuple[list[str], list[str]]:
    valid, invalid = [], []
    seen = set()

    # Ordinary ALL-CAPS English words that can appear in copied descriptions.
    # They are prose, not gift codes; random letters-only codes are still accepted.
    uppercase_prose = {
        "OFFICIAL", "DOWNLOAD", "WECHAT", "ANDROID", "WINDOWS", "GAMEPLAY",
        "FOOTBALL", "SOCCER", "MOBILE", "UPDATE", "WELCOME", "AVAILABLE",
        "WARRANTY", "LICENSE", "INSTALL", "MESSAGE", "FRIEND", "FORWARD",
        "COPYRIGHT", "RESERVED", "RIGHTS", "NOTICE", "WARNING", "SUCCESS",
        "PENDING", "CONFIRMED", "REWARD", "PROMOTION", "LIMITED", "EDITION",
        "PREMIUM", "PLAYERS", "MATCHDAY", "CHAMPIONS", "TOURNAMENT",
        "COMMUNITY", "SUBSCRIBE", "WEBSITE", "IPHONE", "EMULATOR",
        "REDEEM", "PASSWORD", "ACCOUNT", "SUPPORT", "CONTACT", "SEASON",
        "SPECIAL", "BONUS", "FOLLOW", "SHARE", "CLICK", "EVENT",
    }

    def looks_like_code(value: str) -> bool:
        # PES gift codes are short uppercase alphanumeric tokens. Most contain
        # digits, but some are letters-only (e.g. 11 uppercase letters with no
        # digits at all). Accept both shapes; reject lowercase prose, plain
        # Chinese, short acronyms and common ALL-CAPS English prose.
        if not (CODE_RE.fullmatch(value) and 8 <= len(value) <= 20
                and re.search(r"[A-Z]", value) and value.upper() == value):
            return False
        if re.search(r"\d", value):
            return True
        return value not in uppercase_prose

    for raw in items:
        # # starts a human note. Strip it both for file lines and CLI input.
        visible_part = raw.split("#", 1)[0]
        for piece in re.split(r"[\s,，;；、：:|/（）()【】\[\]「」『』《》\"“”'‘’]+", visible_part.strip()):
            if not piece:
                continue
            if looks_like_code(piece):
                if piece not in seen:
                    seen.add(piece)
                    valid.append(piece)
                continue
            # Codes copied together with a Chinese label or punctuation, e.g.
            # “第一弹：ABCD1234EFGH” or “【ABCD1234EFGH】”, are common. Extract only
            # unambiguous code-looking ASCII runs from such a piece.
            embedded = []
            if re.search(r"[^\x00-\x7f]", piece):
                for candidate in re.findall(r"[A-Za-z0-9_-]{8,20}", piece):
                    if looks_like_code(candidate) and candidate not in embedded:
                        embedded.append(candidate)
            if embedded:
                for candidate in embedded:
                    if candidate not in seen:
                        seen.add(candidate)
                        valid.append(candidate)
            else:
                invalid.append(piece)
    return valid, invalid


def decode_text_bytes(data: bytes) -> str:
    """Decode a code/text file written by Notepad, VS Code, WeChat export, etc.

    Handles UTF-8 (with or without BOM), UTF-16 LE/BE and Chinese ANSI (GBK/GB18030).
    """
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace")
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if b"\x00" in data[:400]:
        # UTF-16 without a BOM: guess byte order from where ASCII zero bytes fall.
        even_zeros = data[0:400:2].count(0)
        odd_zeros = data[1:400:2].count(0)
        if odd_zeros > even_zeros:
            return data.decode("utf-16-le", errors="replace")
        if even_zeros > odd_zeros:
            return data.decode("utf-16-be", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gb18030")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def read_text_file_any(path: Path) -> str:
    return decode_text_bytes(Path(path).read_bytes())


def read_code_items(args) -> list[str]:
    if args.codes:
        return list(args.codes)
    path = Path(args.file)
    if not path.is_absolute():
        path = HERE / path
    if not path.exists():
        raise StopBatch("没有找到兑换码文件：%s。请在界面里粘贴兑换码，或把文本文件导入。" % path)
    lines = []
    for line in read_text_file_any(path).splitlines():
        lines.append(line.split("#", 1)[0])
    return lines


def migrate_retried(args, items: list[str], progress: dict) -> None:
    """When --retry-unknown is used, carry forward earlier account results for
    the same code so it is not sent again. The original account and logs stay."""
    account = args.account.strip() or "默认账号"
    if not args.retry_unknown or args.reset:
        return
    prior = progress.setdefault("accounts", {}).setdefault(account, {})
    codes, _ = parse_codes(items)
    sources = [k for k in progress.get("accounts", {}) if k != account and k != getattr(args, "file", "")]
    changed = False
    for code in codes:
        if code in prior:
            continue
        records = [progress["accounts"][src].get(code) for src in sources]
        records = [r for r in records if r and r.get("status") != "pending"]
        if records:
            latest = sorted(records, key=lambda r: r.get("time", ""))[-1]
            prior[code] = dict(latest)
            changed = True
    if changed:
        save_progress(progress)


def redeem_one(chat, code: str, progress: dict, account: str, reply_timeout: float, *,
               emit=None, cancel=None) -> tuple[str, str, bool]:
    """返回 (状态, 回复, 是否继续下一条)。只有回车确实发生后才写日志/进度。"""
    sent = False
    log = emit or say
    try:
        if cancel is not None and cancel.is_set():
            raise CancelledBeforeSend()
        edit = _prepare_input(chat, code)
        if cancel is not None and cancel.is_set():
            # Clear only the exact code this script just entered and verified.
            try:
                if foreground_is(chat) and edit.GetValuePattern().Value == code:
                    auto.SendKeys("{Ctrl}a{Delete}", wait_time=0.1)
            except Exception:
                pass
            raise CancelledBeforeSend()

        before = read_bubbles(chat)
        # Enter is WeChat's send shortcut while the chat input is focused.
        auto.SendKeys("{Enter}", waitTime=0.15)
        sent = True
        record_progress(progress, account, code, "pending", "")
        log("已发送兑换码，等待公众号回复…")
        deadline = time.monotonic() + reply_timeout
        result = None
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                reply = "已停止等待回复；是否已处理未知，请查看微信。不会自动重发。"
                record_progress(progress, account, code, "unconfirmed", reply)
                append_log(account, code, "unconfirmed", reply)
                return "unconfirmed", reply, False
            after = read_bubbles(chat)
            result = classify(new_messages(before, after), code)
            if result is not None:
                break
            time.sleep(0.35)
        if result is None:
            status, reply = "unknown", "等待 %d 秒未识别到公众号回复；结果不明，已停止且不会重发。" % reply_timeout
        else:
            status, reply = result

        if status in ("success", "rejected"):
            # 实测一个触发词只受理一条码。无论公众号是否又发一条提示，
            # 下一条码前都重新发一次「兑换码」触发，不连续硬塞。
            record_progress(progress, account, code, status, reply)
            append_log(account, code, status, reply)
            return status, reply, False
        if status == "busy":
            record_progress(progress, account, code, "busy", reply)
            append_log(account, code, "busy", reply)
            return status, reply, False
        record_progress(progress, account, code, "unknown", reply)
        append_log(account, code, "unknown", reply)
        return status, reply, False
    except CancelledBeforeSend:
        raise
    except StopBatch:
        if sent:
            record_progress(progress, account, code, "pending", "发送后流程被安全停止；请在微信/游戏内确认结果。")
            append_log(account, code, "pending", "发送后流程被安全停止；结果不明，不会自动重发。")
        raise
    except Exception as exc:
        if sent:
            record_progress(progress, account, code, "pending", "发送后脚本异常：%s" % exc)
            append_log(account, code, "pending", "发送后脚本异常：%s" % exc)
        raise StopBatch("处理兑换码时出错：%s" % exc)


def pause_if_configured(args) -> None:
    if args.pause and not args.dry_run and not args.no_pause:
        try:
            input("\n按回车键关闭此窗口…")
        except EOFError:
            pass


def run(args) -> int:
    if args.file != "codes.txt" and args.codes:
        raise StopBatch("不能同时使用命令行兑换码和 --file。")
    try:
        items = read_code_items(args)
    except StopBatch as exc:
        say("[停止] " + str(exc))
        pause_if_configured(args)
        return 2
    codes, invalid = parse_codes(items)
    for bad in invalid[:10]:
        say("[忽略] 不是合法兑换码格式：%r" % bad[:80])
    if invalid:
        say("  只提取 8–20 位的大写兑换码（纯大写字母或含数字都识别）；标题、说明、署名会当作普通文字忽略。")
    if not codes:
        say("没有可执行的兑换码。请在兑换界面粘贴兑换码，或导入保存兑换码的 TXT 文件。")
        pause_if_configured(args)
        return 1

    account = args.account.strip() or "默认账号"
    progress = load_progress()
    if args.reset:
        existing = progress.get("accounts", {}).get(account)
        if existing:
            backup = LOGS / ("progress-backup-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
            LOGS.mkdir(exist_ok=True)
            backup.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
            progress["accounts"][account] = {}
            save_progress(progress)
            say("已归档旧进度：%s" % backup.name)
        say("账号批次：%s（已重置该批次的本地进度；不会撤销微信/游戏内已兑换的码）" % account)
    else:
        say("账号批次：%s（使用 --account 为不同微信账号分别记账）" % account)
    say("解析到 %d 个兑换码；日志：%s" % (len(codes), LOGFILE))

    prior = progress.get("accounts", {}).get(account, {})
    todo = []
    for code in codes:
        if code in prior:
            rec = prior[code]
            say("[跳过] %s：本批次之前已处理（%s，%s）。" % (code, rec.get("status", "?"), rec.get("time", "?")))
        else:
            todo.append(code)
    if not todo:
        say("本批次没有需要发送的新码。若换了微信账号，请用 --account 新名字；不要用 --reset 重发已成功的码。")
        pause_if_configured(args)
        return 0
    if args.dry_run:
        say("预览模式（不打开/不操作微信）。将发送：")
        for code in todo:
            say("  " + code)
        return 0

    say("准备连接电脑版微信。请保持桌面解锁且不要切走窗口；脚本运行时会使用鼠标键盘。")
    processed = []
    stop_reason = None
    try:
        chat = open_official_chat()
        # Wait for the conversation to finish rendering.
        bubbles = wait_for(lambda: read_bubbles(chat), 10, 0.35)
        if not bubbles:
            raise StopBatch("已进入《实况足球》会话，但没有读到聊天内容。请先手动打开确认页面正常后重试。")
        say("已找到《实况足球》公众号会话。每条码前只发送一次触发词「兑换码」。\n")
        for i, code in enumerate(todo, 1):
            say("[%d/%d] 正在输入 %s …" % (i, len(todo), code))
            send_trigger_and_wait(chat, emit=say, cancel=None)
            status, reply, _ = redeem_one(chat, code, progress, account, args.reply_timeout)
            processed.append((code, status, reply))
            label = {"success": "兑换成功（按公众号回复）", "rejected": "未通过（公众号拒绝）", "busy": "公众号繁忙", "unknown": "结果不明"}.get(status, status)
            say("        → %s：%s" % (label, reply))
            if status in ("busy", "unknown", "unconfirmed"):
                stop_reason = "公众号回复需要暂停处理，不会自动重试或重发。"
                break
            # 每条兑换码前重新发一次触发词「兑换码」。
            if i < len(todo) and args.delay > 0:
                time.sleep(args.delay)
    except StopBatch as exc:
        stop_reason = str(exc)
    except KeyboardInterrupt:
        stop_reason = "用户中断。"
    except Exception as exc:
        stop_reason = "未预期错误：%s" % exc
        traceback.print_exc()

    say("\n========== 本次汇总 ==========")
    for code, status, reply in processed:
        say("%s  %s  %s" % ({"success": "成功", "rejected": "拒绝", "busy": "繁忙", "unknown": "未知"}.get(status, status), code, reply))
    if stop_reason:
        say("\n[已安全暂停] " + stop_reason)
    remaining = len(todo) - len(processed)
    if remaining > 0:
        in_flight = progress.get("accounts", {}).get(account, {})
        pending = [c for c, rec in in_flight.items() if rec.get("status") == "pending"]
        if pending:
            say("停止时正在处理的码可能已经发出（见日志中 pending 的记录）。请先查看微信，确认它是否已发送；不会自动重发。")
        else:
            say("停止时正在处理的码若没有日志记录，就未确认发出；请检查微信输入框是否有残留文字。")
        say("还有 %d 个未发送。已发送的码记录在本地进度中；可以直接重跑，脚本只处理剩余项。" % remaining)
    say("逐条日志：%s" % LOGFILE)
    say("游戏奖励到账请在游戏内【礼物盒/邮件】另行确认；兑换成功不等于已到账。")
    pause_if_configured(args)
    return 0 if not stop_reason and remaining == 0 else 1


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="通过电脑版微信《实况足球》官方公众号逐个兑换礼包码")
    p.add_argument("codes", nargs="*", help="可选：在命令行直接给出兑换码；省略则读取 codes.txt")
    p.add_argument("--file", default="codes.txt", help="兑换码文本文件，默认脚本同目录的 codes.txt")
    p.add_argument("--account", default="默认账号", help="本地进度分组名，默认“默认账号”；换另一个微信账号请换一个名字")
    p.add_argument("--reset", action="store_true", help="归档并清空当前 --account 的进度（慎用，会允许重发该批次所有码）")
    p.add_argument("--retry-unknown", action="store_true", help="把其它批次同码的已成功/已用结果带入本批，避免重发（用于补发以前状态未知的码）")
    p.add_argument("--no-pause", action="store_true", help="配合 --pause 时不等待回车（供启动器使用）")
    p.add_argument("--delay", type=float, default=1.5, help="两条之间额外停顿的秒数，默认 1.5")
    p.add_argument("--reply-timeout", type=float, default=35.0, help="等待公众号回复的秒数，默认 35")
    p.add_argument("--dry-run", action="store_true", help="只预览解析结果，不操作微信")
    p.add_argument("--pause", action="store_true", help="结束后等待回车（run.bat 双击运行时自动启用）")
    return p.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(run(parse_args()))
