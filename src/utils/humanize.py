# -*- coding: utf-8 -*-
"""拟人化操作工具模块（支持 off / light / full 三级配置）"""
import ctypes
import math
import os
import random
import time
from typing import Literal, Optional, Tuple

import win32api
import win32con

from ..config import (
    BATCH_SEND_INTERVAL_MAX,
    BATCH_SEND_INTERVAL_MIN,
    HUMANIZE_BATCH_BREAK_EVERY_MAX,
    HUMANIZE_BATCH_BREAK_EVERY_MIN,
    HUMANIZE_BATCH_BREAK_MAX,
    HUMANIZE_BATCH_BREAK_MIN,
    HUMANIZE_CLICK_INNER_RATIO,
    HUMANIZE_MODE,
    HUMANIZE_TYPING_MAX_MS,
    HUMANIZE_TYPING_MIN_MS,
)

HumanizeMode = Literal["off", "light", "full"]
_VALID_MODES = ("off", "light", "full")

# Win32 SendInput 结构体（用于 KEYEVENTF_UNICODE 逐字输入，绕过 IME 干扰）
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_uint32),
        ("wParamL", ctypes.c_ushort),
        ("wParamH", ctypes.c_ushort),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("union", _INPUT_UNION),
    ]


def get_humanize_mode() -> HumanizeMode:
    """获取当前生效的拟人化模式（实时读取环境变量以便热切换与测试）。"""
    raw = os.environ.get("WX4PY_HUMANIZE_MODE", HUMANIZE_MODE).strip().lower()
    if raw in _VALID_MODES:
        return raw  # type: ignore[return-value]
    return "light"


def is_humanize_enabled() -> bool:
    """是否启用了任意级别的拟人化（light 或 full）。"""
    return get_humanize_mode() != "off"


def is_full_humanize() -> bool:
    """是否处于完整拟人化模式（full）。"""
    return get_humanize_mode() == "full"


def skewed_delay(
    base: float,
    spread: float = 0.35,
    min_s: float = 0.02,
    max_s: Optional[float] = None,
) -> float:
    """
    生成截断对数正态分布的偏态随机延时。

    相比均匀分布，真人停顿更符合“多数偏快、偶发略慢”的右偏特征。
    """
    base = max(base, min_s)
    upper = max_s if max_s is not None else max(base * 2.2, min_s + 0.05)
    mode = get_humanize_mode()
    if mode == "off":
        return base

    sigma = spread * (1.15 if mode == "full" else 0.85)
    mu = math.log(base)
    val = random.lognormvariate(mu, sigma)
    return max(min_s, min(upper, val))


def human_sleep(
    base: float,
    spread: float = 0.35,
    min_s: float = 0.02,
    max_s: Optional[float] = None,
) -> float:
    """按当前拟人化模式执行睡眠并返回实际等待时长（秒）。"""
    delay = skewed_delay(base, spread=spread, min_s=min_s, max_s=max_s)
    time.sleep(delay)
    return delay


def key_press_delay() -> float:
    """返回单次按键按压或组合键步骤间隔（秒）。"""
    if not is_humanize_enabled():
        return 0.05
    return random.uniform(0.030, 0.095)


def human_ctrl_hotkey(key_code: int) -> None:
    """通过 Win32 发送带拟人化节奏的 Ctrl+<key> 组合键。"""
    win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
    time.sleep(key_press_delay())
    win32api.keybd_event(key_code, 0, 0, 0)
    time.sleep(key_press_delay())
    win32api.keybd_event(key_code, 0, win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(key_press_delay())
    win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)


def human_press_key(key_code: int) -> None:
    """通过 Win32 发送带拟人化按压时长的单键。"""
    win32api.keybd_event(key_code, 0, 0, 0)
    time.sleep(key_press_delay())
    win32api.keybd_event(key_code, 0, win32con.KEYEVENTF_KEYUP, 0)


def _send_unicode_char(ch: str) -> bool:
    """使用 Win32 SendInput + KEYEVENTF_UNICODE 注入单个字符（绕过 IME）。"""
    units = ch.encode("utf-16-le")
    code_units = [
        int.from_bytes(units[i : i + 2], "little") for i in range(0, len(units), 2)
    ]
    user32 = ctypes.windll.user32
    for code in code_units:
        down = _INPUT(
            type=_INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=_KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
            ),
        )
        up = _INPUT(
            type=_INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=_KEYBDINPUT(
                    wVk=0,
                    wScan=code,
                    dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP,
                    time=0,
                    dwExtraInfo=0,
                )
            ),
        )
        sent = user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_INPUT))
        if sent != 1:
            return False
        time.sleep(random.uniform(0.012, 0.032))
        user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT))
    return True


def human_type_text(text: str, control=None) -> bool:
    """
    按当前模式输入短文本（主要用于搜索框关键词）。

    - off / light: 优先使用 control.SendKeys(text)
    - full: 使用 KEYEVENTF_UNICODE 逐字输入并加入自然敲击间隔；若失败则回退 SendKeys。
    """
    if not text:
        return True

    if is_full_humanize():
        min_s = max(0.02, HUMANIZE_TYPING_MIN_MS / 1000.0)
        max_s = max(min_s + 0.02, HUMANIZE_TYPING_MAX_MS / 1000.0)
        all_ok = True
        for idx, ch in enumerate(text):
            if not _send_unicode_char(ch):
                all_ok = False
                break
            if idx < len(text) - 1:
                # 偶发微小思考停顿（约 12% 概率）
                if random.random() < 0.12:
                    time.sleep(random.uniform(max_s, max_s * 1.65))
                else:
                    time.sleep(random.uniform(min_s, max_s))
        if all_ok:
            return True

    if control is not None:
        control.SendKeys(text)
        return True
    return False


def random_point_in_rect(
    rect,
    inner_ratio: float = HUMANIZE_CLICK_INNER_RATIO,
) -> Optional[Tuple[int, int]]:
    """
    在控件 BoundingRectangle 的安全内部区域生成随机点击坐标。

    若矩形无效或宽高不足，返回 None 以便调用方回退默认点击。
    """
    if rect is None:
        return None
    try:
        left, top, right, bottom = int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    except Exception:
        return None

    width = right - left
    height = bottom - top
    if width < 4 or height < 4:
        return None

    screen_w = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
    screen_h = win32api.GetSystemMetrics(win32con.SM_CYSCREEN)
    if right <= 0 or bottom <= 0 or left >= screen_w or top >= screen_h:
        return None

    ratio = max(0.2, min(0.85, inner_ratio))
    margin_x = max(1, int(width * (1.0 - ratio) / 2.0))
    margin_y = max(1, int(height * (1.0 - ratio) / 2.0))

    x_min = max(0, left + margin_x)
    x_max = min(screen_w - 1, right - margin_x)
    y_min = max(0, top + margin_y)
    y_max = min(screen_h - 1, bottom - margin_y)

    if x_min >= x_max:
        x = max(0, min(screen_w - 1, (left + right) // 2))
    else:
        # 使用三角分布使落点偏向中心但不固定在正中心
        x = int(random.triangular(x_min, x_max, (x_min + x_max) / 2.0))

    if y_min >= y_max:
        y = max(0, min(screen_h - 1, (top + bottom) // 2))
    else:
        y = int(random.triangular(y_min, y_max, (y_min + y_max) / 2.0))

    return x, y


def move_mouse_bezier(
    target_x: int,
    target_y: int,
    duration: Optional[float] = None,
) -> None:
    """
    使用三次贝塞尔曲线 + 缓入缓出速度曲线将鼠标平滑移动至目标坐标。
    """
    try:
        start_x, start_y = win32api.GetCursorPos()
    except Exception:
        win32api.SetCursorPos((target_x, target_y))
        return

    dx = target_x - start_x
    dy = target_y - start_y
    dist = math.hypot(dx, dy)
    if dist < 4.0:
        win32api.SetCursorPos((target_x, target_y))
        return

    if duration is None:
        # 距离越远移动越久，控制在 120ms ~ 340ms
        duration = max(0.12, min(0.34, 0.10 + dist / 3200.0 + random.uniform(0.0, 0.06)))

    steps = max(10, min(26, int(dist / 28) + random.randint(6, 12)))

    # 垂直方向的随机弧度偏移，模拟手腕自然弧线
    perp_x = -dy / dist
    perp_y = dx / dist
    bend_scale = min(65.0, max(8.0, dist * random.uniform(0.06, 0.18)))
    direction = random.choice((-1.0, 1.0))

    c1x = start_x + dx * random.uniform(0.22, 0.38) + perp_x * bend_scale * direction
    c1y = start_y + dy * random.uniform(0.22, 0.38) + perp_y * bend_scale * direction
    c2x = start_x + dx * random.uniform(0.62, 0.80) + perp_x * bend_scale * direction * random.uniform(0.4, 0.9)
    c2y = start_y + dy * random.uniform(0.62, 0.80) + perp_y * bend_scale * direction * random.uniform(0.4, 0.9)

    step_sleep = duration / steps
    for i in range(1, steps + 1):
        raw_t = i / steps
        # smoothstep 缓入缓出
        t = raw_t * raw_t * (3.0 - 2.0 * raw_t)
        u = 1.0 - t
        bx = (u**3) * start_x + 3 * (u**2) * t * c1x + 3 * u * (t**2) * c2x + (t**3) * target_x
        by = (u**3) * start_y + 3 * (u**2) * t * c1y + 3 * u * (t**2) * c2y + (t**3) * target_y
        if i < steps:
            bx += random.uniform(-1.2, 1.2)
            by += random.uniform(-1.2, 1.2)
        win32api.SetCursorPos((int(round(bx)), int(round(by))))
        time.sleep(step_sleep * random.uniform(0.75, 1.25))

    win32api.SetCursorPos((target_x, target_y))


def human_click_control(ctrl, double_click: bool = False) -> bool:
    """
    按当前拟人化模式点击指定 UIA 控件。

    - off: 保持原有 Click(simulateMove=False)
    - light: 控件安全区随机落点 + 随机按压时长
    - full: 贝塞尔曲线平滑移动至安全区随机落点 + 随机按压时长
    - 任何坐标获取失败均自动回退原生 UIA Click。
    """
    mode = get_humanize_mode()
    if mode == "off":
        if double_click:
            ctrl.DoubleClick(simulateMove=False)
        else:
            ctrl.Click(simulateMove=False)
        return True

    point = None
    try:
        rect = ctrl.BoundingRectangle
        point = random_point_in_rect(rect)
    except Exception:
        point = None

    if point is None:
        if double_click:
            ctrl.DoubleClick(simulateMove=False)
        else:
            ctrl.Click(simulateMove=False)
        return True

    tx, ty = point
    if mode == "full":
        move_mouse_bezier(tx, ty)
        time.sleep(random.uniform(0.025, 0.075))
    else:
        win32api.SetCursorPos((tx, ty))
        time.sleep(random.uniform(0.015, 0.045))

    clicks = 2 if double_click else 1
    for i in range(clicks):
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(random.uniform(0.038, 0.095))
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        if i < clicks - 1:
            time.sleep(random.uniform(0.06, 0.12))
    return True


def preview_pause_for_text(text: str, default_interval: float = 0.3) -> float:
    """
    粘贴消息后、按回车前的“扫一眼确认”停顿。

    - off: 固定 default_interval
    - light: 0.25~0.55s 随机停顿
    - full: 按文本长度缩放至 0.45~1.8s
    """
    mode = get_humanize_mode()
    if mode == "off":
        time.sleep(default_interval)
        return default_interval

    if mode == "light":
        return human_sleep(0.36, spread=0.25, min_s=0.22, max_s=0.58)

    length = len(text or "")
    base = min(1.35, 0.45 + length * 0.006)
    return human_sleep(base, spread=0.28, min_s=0.40, max_s=1.85)


def human_scroll_wheel(
    cx: int,
    cy: int,
    delta: int,
    steps: int,
    step_delay: float,
    settle_time: float,
) -> None:
    """按当前拟人化模式执行滚轮滚动。"""
    mode = get_humanize_mode()
    if mode == "off":
        win32api.SetCursorPos((cx, cy))
        for _ in range(steps):
            win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
            time.sleep(step_delay)
        time.sleep(settle_time)
        return

    ox = cx + random.randint(-28, 28)
    oy = cy + random.randint(-24, 24)
    if mode == "full":
        move_mouse_bezier(ox, oy, duration=random.uniform(0.08, 0.18))
    else:
        win32api.SetCursorPos((ox, oy))

    actual_steps = max(2, steps + random.randint(-1, 2))
    sign = 1 if delta >= 0 else -1
    base_mag = abs(delta)

    for _ in range(actual_steps):
        # 滚轮每格 120 的整数倍
        notches = max(1, int(round(base_mag / 120.0)) + random.randint(-1, 1))
        win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, sign * notches * 120, 0)
        human_sleep(step_delay, spread=0.35, min_s=0.03, max_s=max(0.25, step_delay * 2.2))

    # full 模式偶发短暂浏览停顿
    extra = random.uniform(0.25, 0.65) if (mode == "full" and random.random() < 0.2) else 0.0
    human_sleep(settle_time + extra, spread=0.25, min_s=0.15, max_s=settle_time * 2.0 + 0.7)


class BatchPacer:
    """批量发送节律控制器（负责目标间偏态延时与周期性疲劳长歇）。"""

    def __init__(self) -> None:
        self._sent_since_break = 0
        self._next_break_at = random.randint(
            HUMANIZE_BATCH_BREAK_EVERY_MIN,
            max(HUMANIZE_BATCH_BREAK_EVERY_MIN, HUMANIZE_BATCH_BREAK_EVERY_MAX),
        )

    def wait_next(self) -> float:
        """在两个批量目标之间等待，返回实际等待秒数。"""
        mode = get_humanize_mode()
        if mode == "off":
            delay = random.uniform(BATCH_SEND_INTERVAL_MIN, BATCH_SEND_INTERVAL_MAX)
            time.sleep(delay)
            return delay

        self._sent_since_break += 1
        if mode == "full" and self._sent_since_break >= self._next_break_at:
            self._sent_since_break = 0
            self._next_break_at = random.randint(
                HUMANIZE_BATCH_BREAK_EVERY_MIN,
                max(HUMANIZE_BATCH_BREAK_EVERY_MIN, HUMANIZE_BATCH_BREAK_EVERY_MAX),
            )
            delay = random.uniform(HUMANIZE_BATCH_BREAK_MIN, HUMANIZE_BATCH_BREAK_MAX)
            time.sleep(delay)
            return delay

        if mode == "full":
            return human_sleep(4.6, spread=0.35, min_s=3.0, max_s=7.8)

        # light
        return human_sleep(3.2, spread=0.28, min_s=2.2, max_s=4.8)
