# 微信 4.1.x 登录后 UIA 退化为 2 个节点的修复流程（静音 NVDA 方案）

## 现象与根因

在微信 **4.1.10+ / 4.1.12+** 上，部分账号会出现以下现象：

- **登录前**：`mmui::LoginWindow` 正常暴露 20+ 个 UIA 节点。
- **登录后**：主窗口退化为 `Qt51514QWindowIcon`，即使已设置 `HKCU\SOFTWARE\Microsoft\Narrator\NoRoam\RunningState = 1`、开启 `SPI_SETSCREENREADER` 并启动系统自带讲述人（`Narrator.exe`），底层 `WM_GETOBJECT` 仍返回 `0x0`，`comtypes FindAll(TreeScope_Subtree)` 也只能看到 2 个空壳节点（`微信` + `Weixin`），导致搜索框和输入框均无法定位。

原因在于微信 4.1.x 的 `Weixin.dll` 内置了账号级无障碍门控（`clicfg_accessible_check_narrator`），命中云控的账号不再仅凭 `RunningState=1` 暴露主窗口 UIA，而是检查进程是否加载了白名单读屏软件 DLL（如 `nvdaHelperRemote.dll`）。

## 解决方案：静音便携版 NVDA

运行开源免费读屏软件 **NVDA**（配置为完全静音、无欢迎弹窗、不自动检查更新），微信启动后会自动加载其 `nvdaHelperRemote.dll`，从而恢复完整的原生 `mmui::MainWindow` UIA 控件树（80+ 节点），`wx4py` 的 `FindAll` 方案零改动即可精准工作。

### 一键部署与验证

在目标 Windows 桌面会话中运行：

```powershell
python scripts/setup_nvda_silent.py --autostart --restart-wechat
```

脚本会自动完成以下步骤：
1. 关闭系统自带讲述人（`Narrator.exe`），避免冲突。
2. 下载并静默解压便携版 NVDA 到 `C:\nvda`（不写注册表，解压完自动清理安装包）。
3. 写入静音配置 `C:\nvda\userConfig\nvda.ini`（`synth = silence`、关闭欢迎弹窗和更新提醒）。
4. 将静音 NVDA 写入当前用户开机自启目录（`nvda-silent-wx4py.bat`）。
5. 启动 `C:\nvda\nvda.exe`，重启微信（带 `QT_ACCESSIBILITY=1`），并在登录后校验 `mmui::MainWindow` 的 UIA 节点数。

### 代码层自动衔接

`wx4py` 已在 `src/core/win32.py` 和 `src/core/window.py` 中集成自动检查：
- `ensure_nvda_running()`：当本机存在 `C:\nvda\nvda.exe`（或通过环境变量 `WX4PY_NVDA_PATH` 指定路径）且未运行时，连接微信前自动以静音模式拉起。
- **关键顺序**：**NVDA 必须先于 `Weixin.exe` 启动**，微信进程才会加载 `nvdaHelperRemote.dll`；如果微信已经先启动且 UIA 只有 2 个节点，启动 NVDA 后需要重启一次微信。

## 合规与风控说明

- NVDA 属于正规开源无障碍读屏软件，不修改微信内存、不注入私有协议 Hook，仅触发微信自身合法的无障碍支持，**单纯运行 NVDA 不会触发外挂封号**。
- 实际使用中仍需控制发送频率、避免短时间高频群发相同内容，防止触发微信行为风控。
