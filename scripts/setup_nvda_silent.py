# -*- coding: utf-8 -*-
"""
一键部署并启动静音便携版 NVDA，以恢复微信 4.1.x 主窗口原生 UIA 控件树。

适用场景：
- 微信 4.1.10+ / 4.1.12+ 登录后主窗口退化为 Qt51514QWindowIcon（仅 2 个 UIA 节点）
- 即使已设置 RunningState=1 且开启系统讲述人，FindAll(TreeScope_Subtree) 仍只返回 2 个节点

用法：
    python scripts/setup_nvda_silent.py
    python scripts/setup_nvda_silent.py --autostart --restart-wechat
"""
import argparse
import os
import subprocess
import sys
import time
import urllib.request

NVDA_DOWNLOAD_URL = "https://download.nvaccess.org/releases/stable/nvda_2026.3.2.exe"
DEFAULT_NVDA_DIR = r"C:\nvda"

NVDA_SILENT_INI = """[general]
showWelcomeDialogAtStartup = False
playStartAndExitSounds = False

[speech]
synth = silence

[update]
autoCheck = False
startupNotification = False
"""


def run_cmd(cmd: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def is_nvda_running() -> bool:
    out = subprocess.check_output(
        ["tasklist", "/FO", "CSV", "/NH"],
        text=True,
        encoding="gbk",
        errors="replace",
        timeout=5,
    ).lower()
    return ("nvda.exe" in out) or ("nvda_nouiaccess.exe" in out)


def stop_narrator() -> None:
    run_cmd(["taskkill", "/F", "/IM", "Narrator.exe"], timeout=10)


def download_installer(url: str, dest: str) -> None:
    if os.path.isfile(dest) and os.path.getsize(dest) > 30 * 1024 * 1024:
        print(f"[NVDA] 复用已有安装包: {dest}")
        return
    print(f"[NVDA] 正在下载: {url}")
    # 优先使用 curl（支持断点续传）
    res = run_cmd(["curl", "-L", "-C", "-", "-sS", "-o", dest, url], timeout=300)
    if res.returncode != 0 or not os.path.isfile(dest):
        urllib.request.urlretrieve(url, dest)
    print(f"[NVDA] 下载完成: {os.path.getsize(dest) / 1048576:.1f} MB")


def extract_portable(installer: str, target_dir: str) -> None:
    exe = os.path.join(target_dir, "nvda.exe")
    if os.path.isfile(exe):
        print(f"[NVDA] 已存在便携版: {exe}")
        return
    print(f"[NVDA] 正在静默解压便携版到 {target_dir} ...")
    run_cmd([installer, "--create-portable-silent", f"--portable-path={target_dir}"], timeout=180)
    if not os.path.isfile(exe):
        raise RuntimeError(f"便携版解压失败，未找到 {exe}")
    print(f"[NVDA] 解压完成: {exe}")


def write_silent_config(target_dir: str) -> str:
    cfg_dir = os.path.join(target_dir, "userConfig")
    os.makedirs(cfg_dir, exist_ok=True)
    ini_path = os.path.join(cfg_dir, "nvda.ini")
    with open(ini_path, "w", encoding="utf-8") as f:
        f.write(NVDA_SILENT_INI)
    print(f"[NVDA] 已写入静音配置: {ini_path}")
    return ini_path


def configure_autostart(target_dir: str) -> str:
    startup_dir = os.path.join(
        os.environ.get("APPDATA", ""),
        r"Microsoft\Windows\Start Menu\Programs\Startup",
    )
    os.makedirs(startup_dir, exist_ok=True)
    bat_path = os.path.join(startup_dir, "nvda-silent-wx4py.bat")
    exe = os.path.join(target_dir, "nvda.exe")
    with open(bat_path, "w", encoding="utf-8") as f:
        f.write(f'@echo off\r\nstart "" "{exe}"\r\n')
    print(f"[NVDA] 已配置开机自启: {bat_path}")
    return bat_path


def start_nvda(target_dir: str) -> None:
    if is_nvda_running():
        print("[NVDA] 已在运行")
        return
    exe = os.path.join(target_dir, "nvda.exe")
    subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(5)
    if not is_nvda_running():
        raise RuntimeError("NVDA 启动后未检测到进程")
    print("[NVDA] 已在后台静音启动")


def restart_wechat() -> None:
    print("[WeChat] 正在重启微信以便加载 nvdaHelperRemote.dll ...")
    run_cmd(["taskkill", "/F", "/IM", "Weixin.exe", "/T"], timeout=10)
    run_cmd(["taskkill", "/F", "/IM", "WeChatAppEx.exe", "/T"], timeout=10)
    time.sleep(2)
    exe = r"C:\Program Files\Tencent\Weixin\Weixin.exe"
    if not os.path.isfile(exe):
        print(f"[WeChat] 未找到默认路径 {exe}，请手动启动微信")
        return
    env = os.environ.copy()
    env["QT_ACCESSIBILITY"] = "1"
    subprocess.Popen([exe], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("[WeChat] 已重新拉起微信，请完成登录（点击“进入微信”或扫码）")


def verify_uia() -> None:
    try:
        import win32gui
        import comtypes.client as cc
        import comtypes.gen.UIAutomationClient as UIA

        hwnds = []
        win32gui.EnumWindows(
            lambda h, _: hwnds.append((h, win32gui.GetWindowText(h), win32gui.GetClassName(h)))
            if win32gui.IsWindowVisible(h) and "Qt" in (win32gui.GetClassName(h) or "")
            else None,
            None,
        )
        if not hwnds:
            print("[Verify] 当前未发现可见微信 Qt 窗口")
            return
        uia = cc.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=UIA.IUIAutomation)
        for h, title, _ in hwnds:
            el = uia.ElementFromHandle(h)
            total = el.FindAll(UIA.TreeScope_Subtree, uia.CreateTrueCondition()).Length
            print(f"[Verify] HWND={h} title={title!r} uiaClass={el.CurrentClassName!r} uiaNodes={total}")
    except Exception as e:
        print(f"[Verify] 跳过 UIA 校验: {e}")


def main() -> None:
    parser = argparse.ArgumentParser(description="部署静音便携版 NVDA 以恢复微信 4.1.x 原生 UIA")
    parser.add_argument("--dir", default=DEFAULT_NVDA_DIR, help=f"NVDA 便携版安装目录（默认 {DEFAULT_NVDA_DIR}）")
    parser.add_argument("--url", default=NVDA_DOWNLOAD_URL, help="NVDA 安装包下载地址")
    parser.add_argument("--autostart", action="store_true", help="添加到当前用户开机自启目录")
    parser.add_argument("--restart-wechat", action="store_true", help="启动 NVDA 后自动重启微信")
    parser.add_argument("--keep-installer", action="store_true", help="保留下载的安装包")
    args = parser.parse_args()

    installer = os.path.join(os.environ.get("TEMP", r"C:\Windows\Temp"), "nvda_setup.exe")
    stop_narrator()
    if not os.path.isfile(os.path.join(args.dir, "nvda.exe")):
        download_installer(args.url, installer)
        extract_portable(installer, args.dir)
        if not args.keep_installer and os.path.isfile(installer):
            try:
                os.remove(installer)
            except OSError:
                pass
    write_silent_config(args.dir)
    if args.autostart:
        configure_autostart(args.dir)
    start_nvda(args.dir)
    if args.restart_wechat:
        restart_wechat()
        time.sleep(6)
    verify_uia()


if __name__ == "__main__":
    main()
