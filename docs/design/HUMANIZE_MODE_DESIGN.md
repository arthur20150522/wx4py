# wx4py 拟人化操作分级开发文档（Humanize Mode）

## 1. 背景与目标

当前 `wx4py` 基于 Windows UI Automation（UIA）与 Win32 输入事件驱动微信 4.1.x 客户端，在配合静音 NVDA 后已能稳定获取完整原生控件树。但在高频或定时任务场景下，现有实现仍存在明显的自动化机械特征：

1. **硬编码固定延时**：热键按下/抬起固定 `0.05s`、聚焦后固定 `0.2s`、清空固定 `0.1s`、搜索等待固定 `1.0s`、打开聊天固定 `0.8s`、发送后固定 `0.3s`。
2. **鼠标瞬移与正中心点击**：多处调用 `Click(simulateMove=False)` 或 `SetCursorPos((cx, cy))`，光标瞬间跳到控件几何正中心像素。
3. **固定单一路径**：每次发送都机械执行“点击搜索框 → `Ctrl+F` → `Ctrl+A` → `Delete` → 一次性写入关键词 → 点击结果 → 点击输入框 → `Ctrl+A` → `Delete` → `Ctrl+V` → `Enter`”，即便输入框本就为空或已在当前会话中。
4. **批量节律单一**：`batch_send` 仅在 `2.0~3.0s` 间均匀随机，缺少真人“连续发几条后稍作停顿”的节律变化。

**本次改造目标**：
- 在不破坏现有发送成功率与向后兼容性的前提下，引入 **三级可配置拟人化模式**（`off` / `light` / `full`）。
- 通过环境变量 `WX4PY_HUMANIZE_MODE` 统一控制，支持按场景灵活切换与一键回退。

---

## 2. 分级配置设计

通过环境变量 `WX4PY_HUMANIZE_MODE` 控制（未设置时默认 `light`）：

| 能力维度 | `off`（极速/原始模式） | `light`（轻量拟人，默认） | `full`（完整拟人，推荐生产） |
| --- | --- | --- | --- |
| 时序分布 | 原有固定 `sleep` | 截断对数正态随机延时（偏态分布） | 截断对数正态随机延时（略宽） |
| 组合键节奏 | 固定 `50ms` 间隔 | `30~95ms` 随机按压与间隔 | `30~95ms` 随机按压与间隔 |
| 鼠标点击落点 | 控件正中心瞬移 | 控件内 `60%` 安全区域随机落点 + 随机按压时长 | 控件内 `60%` 安全区域随机落点 + 三次贝塞尔曲线移动 + 随机按压时长 |
| 搜索框聚焦 | 每次点击 + `Ctrl+F` | 优先键盘 `Ctrl+F`，失败回退点击 | 优先键盘 `Ctrl+F`，失败回退点击 |
| 冗余清空优化 | 每次 `Ctrl+A` + `Delete` | 检测输入框为空时跳过冗余清空 | 检测输入框为空时跳过冗余清空 |
| 搜索词输入 | 整串 `SendKeys` | 整串 `SendKeys` | Win32 `KEYEVENTF_UNICODE` 逐字输入（`55~165ms`/字，绕过 IME 干扰，失败回退） |
| 发送前预览停顿 | 固定 `0.3s` | `0.25~0.55s` 随机停顿 | 按消息字数动态计算 `0.45~1.8s` 预览停顿 |
| 滚轮采集节奏 | 固定步数/步长/间隔 | 随机步数、步长与间隔 + 轻微光标偏移 | 随机步数、步长与间隔 + 偶发浏览停顿 |
| 批量发送节律 | `2.0~3.0s` 均匀随机 | `2.5~4.5s` 偏态随机 | `3.0~7.5s` 偏态随机 + 每 `5~8` 条随机长歇 `15~32s` |

### 相关环境变量（均可选）

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `WX4PY_HUMANIZE_MODE` | `light` | 分级模式：`off` / `light` / `full` |
| `WX4PY_HUMANIZE_CLICK_INNER_RATIO` | `0.6` | 控件内随机落点安全区比例（0.2~0.85） |
| `WX4PY_HUMANIZE_TYPING_MIN_MS` | `55` | `full` 模式逐字输入最小间隔（毫秒） |
| `WX4PY_HUMANIZE_TYPING_MAX_MS` | `165` | `full` 模式逐字输入最大间隔（毫秒） |
| `WX4PY_HUMANIZE_BATCH_BREAK_EVERY_MIN` | `5` | `full` 模式批量长歇触发最小条数 |
| `WX4PY_HUMANIZE_BATCH_BREAK_EVERY_MAX` | `8` | `full` 模式批量长歇触发最大条数 |

---

## 3. 架构与模块改造

### 3.1 新增 `src/utils/humanize.py`
集中封装所有拟人化原子能力，避免在业务页面中散落 `random` 与底层 Win32 调用：
- `get_humanize_mode() -> Literal["off", "light", "full"]`：实时读取环境变量并做合法性兜底。
- `human_sleep(base, spread=0.35, min_s=0.02, max_s=None)`：在 `off` 模式下退化为 `time.sleep(base)`；在 `light`/`full` 下按对数正态分布生成偏态随机等待。
- `human_ctrl_hotkey(vk_code)` / `human_press_key(vk_code)`：带按压与释放抖动的键盘事件。
- `random_point_in_rect(rect, inner_ratio)`：计算控件安全区域内的随机屏幕坐标。
- `move_mouse_bezier(target_x, target_y, duration=None)`：三次贝塞尔曲线 + 缓入缓出速度曲线（`smoothstep`）+ 细微手部抖动，确保平滑移动到目标点。
- `human_click_control(ctrl, double_click=False)`：
  - `off`：直接调用 `ctrl.Click(simulateMove=False)`；
  - `light`：移至安全区随机点并执行带随机按压时长的点击；
  - `full`：贝塞尔曲线移动至安全区随机点并执行带随机按压时长的点击；
  - 任何坐标读取异常时自动回退至原生 `ctrl.Click()`。
- `human_type_text(text, control=None)`：在 `full` 模式下通过 `SendInput` (`KEYEVENTF_UNICODE`) 逐字输入，支持中英文且不受输入法状态影响；异常时自动回退 `control.SendKeys(text)`。
- `preview_pause_for_text(text)`：根据待发消息长度计算发送前自然停顿。
- `human_scroll_wheel(cx, cy, delta, steps, step_delay, settle_time)`：带坐标微偏移与步长/间隔抖动的滚轮滚动。
- `BatchPacer`：维护批量发送计数器，负责目标间偏态间隔与 `full` 模式的周期性疲劳长歇。

### 3.2 更新 `src/config.py`
新增 `HUMANIZE_MODE` 及相关可调参数常量，保持所有既有配置项不变。

### 3.3 更新 `src/features/chat.py`
将以下链路接入 `humanize`：
1. `_send_ctrl_hotkey_static` → `human_ctrl_hotkey`
2. `prepare_input_for_paste` → `human_click_control` + 空输入框跳过冗余清空 + `human_sleep`
3. `paste_text_into_focused_input` → `human_ctrl_hotkey(VK_V)` + `preview_pause_for_text`
4. `send_text_via_input` → `human_press_key(VK_RETURN)`（失败回退 `SendKeys('{Enter}')`）+ `human_sleep`
5. `_input_search` → `light`/`full` 优先键盘 `Ctrl+F` 聚焦、空框跳过清空、`full` 模式逐字输入关键词 + `human_sleep`
6. `_open_chat_once` → `human_click_control` 点击搜索结果 + `human_sleep`
7. `batch_send` → 使用 `BatchPacer` 控制目标间隔与周期性长歇
8. `_scroll_message_list` → 使用 `human_scroll_wheel`

---

## 4. 风险控制与降级策略

1. **严禁向微信主窗口发送 `Esc`**：保持与线上 `bridge.py` 白屏防护一致，拟人化逻辑不向顶层主窗口注入 `Esc`。
2. **中文长消息保留剪贴板粘贴**：仅在 `full` 模式的短搜索词中使用 `KEYEVENTF_UNICODE` 逐字输入，正文发送继续走剪贴板 `Ctrl+V` + 预览停顿，兼顾多行文本、Emoji 与稳定性。
3. **坐标越界与零宽高保护**：当 UIA 控件 `BoundingRectangle` 不可用、宽高过小或超出屏幕范围时，直接回退原生 `ctrl.Click()`。
4. **一键回退**：任何时候设置 `WX4PY_HUMANIZE_MODE=off` 即可完全恢复原始极速逻辑，无需回滚代码。

---

## 5. 自测与部署验收

### 5.1 自动化单元测试
- 语法编译检查：`python -m py_compile src/config.py src/utils/humanize.py src/features/chat.py`
- 三档模式切换校验：`off` / `light` / `full` 下 `get_humanize_mode()`、`human_sleep()`、`random_point_in_rect()`、`BatchPacer` 行为验证。

### 5.2 实机端到端自测（`WX4PY_HUMANIZE_MODE=full`）
1. 向 **`文件传输助手`** 发送测试消息，验证搜索逐字输入、贝塞尔鼠标移动点击、剪贴板粘贴、预览停顿与发送成功。
2. 向 **`白龙`** 发送测试消息，验证真实联系人搜索、切换会话与发送成功。
3. 检查 `wx4py_send_audit.jsonl` 与运行日志无报错。

### 5.3 生产部署
1. 同步更新文件至 `C:\Python314\Lib\site-packages\wx4py\`。
2. 配置环境变量 `WX4PY_HUMANIZE_MODE=full`，重启 PM2 服务 `wx-bridge`（`--update-env`）并 `pm2 save`。
3. 校验 `/status` 与 `/health` 返回 `connected: true, state: "ok"`，确认服务运行于 `full` 模式。
