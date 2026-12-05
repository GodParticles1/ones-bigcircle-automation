"""Read a packaged Relay's existing diagnostic contract from the Tk workbench."""

import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import subprocess
import sys
import tempfile
from threading import Thread
import tkinter as tk
from tkinter import filedialog, ttk

from history_private_path import local_root, read_leaf


SCHEMA = "ones.connection-diagnostic/v1"
RELAY_LABELS = {
    "NOT_RUNNING": "未启动",
    "PROCESS_OWNERSHIP_NOT_VERIFIED": "无法确认 Relay 进程归属",
    "HEALTH_UNAVAILABLE": "无法读取 Relay 健康状态",
    "RELAY_IDENTITY_MISMATCH": "监听进程身份不符",
    "RELAY_VERSION_MISMATCH": "实际 Relay 版本与安装包不符",
    "AUTHENTICATED_STATUS_UNAVAILABLE": "无法读取经认证的状态",
    "AUTHENTICATED_STATUS_INVALID": "经认证的状态格式无效",
    "HEALTHY": "运行正常",
}
EXECUTOR_LABELS = {
    "NOT_OBSERVED": "未知",
    "NO_CURRENT_HEARTBEAT": "没有本次启动后的心跳",
    "FRESH_EXECUTOR_NOT_UNIQUE": "存在多个新鲜心跳",
    "CURRENT_EXECUTOR_INCOMPATIBLE": "当前心跳与只读要求不符",
    "CURRENT_READ_ONLY_HEARTBEAT": "已读到本次启动后的只读心跳",
}
PORT_LABELS = {"MATCH": "端口一致", "RELAY_PORT_MISMATCH": "Bridge 与 Relay 端口不一致"}
ERROR_LABELS = {
    "INSTALLATION": "无法校验所选安装目录或读取其诊断。",
    "TIMEOUT": "连接检查超时。请核对 Relay 后再试。",
    "UNAVAILABLE": "当前系统或便携包缺少 PowerShell 7 诊断运行组件。",
    "EXECUTION_POLICY": "当前 PowerShell 策略不允许运行连接诊断。",
    "INVALID": "诊断返回的数据无法校验。",
    "PORT_MISMATCH": "该 Relay 安装目录的端口与当前工作台目标不同。请选择匹配的目录。",
}


def safe_report(report):
    if not isinstance(report, dict):
        raise ValueError("invalid report")
    enums = {
        "schema": {SCHEMA},
        "extensionEnabled": {"UNKNOWN"},
        "siteAuthorization": {"UNKNOWN"},
        "readOnlyPairing": {"NOT_SUPPORTED_BY_BUNDLE"},
        "writerAvailability": {"HOLD_WRITER_FIX"},
        "relayStatus": RELAY_LABELS,
        "executorStatus": EXECUTOR_LABELS,
        "relayPortAgreement": PORT_LABELS,
    }
    clean = {}
    for key, allowed in enums.items():
        value = report.get(key)
        if not isinstance(value, str) or value not in allowed:
            raise ValueError("invalid diagnostic state")
        clean[key] = value
    if "readOnlyPairingBlocker" in report:
        if report["readOnlyPairingBlocker"] != "BLOCKED_NO_TRUSTED_ISSUER":
            raise ValueError("invalid pairing blocker")
        clean["readOnlyPairingBlocker"] = report["readOnlyPairingBlocker"]
    for key in ("packageVersion", "bridgeVersionExpected", "relayVersionExpected",
                "bridgeVersionObserved", "relayVersionObserved", "sourceHead"):
        value = report.get(key)
        if value is None and key.endswith("Observed"):
            clean[key] = None
            continue
        shape = r"[0-9a-f]{40}" if key == "sourceHead" else r"[0-9]{1,4}(?:\.[0-9]{1,4}){2}"
        if not isinstance(value, str) or not re.fullmatch(shape, value):
            raise ValueError("invalid diagnostic version")
        clean[key] = value
    for key, low, high in (("bridgePort", 1024, 65535), ("relayConfiguredPort", 1024, 65535),
                           ("freshExecutorCount", 0, 10), ("previousProcessHeartbeatCount", 0, 10)):
        value = report.get(key)
        if value is None and key.endswith("Count"):
            clean[key] = None
            continue
        if type(value) is not int or not low <= value <= high:
            raise ValueError("invalid diagnostic number")
        clean[key] = value
    clean["relayAddress"] = "http://127.0.0.1:" + str(clean["relayConfiguredPort"])
    return clean


def diagnostic_powershell():
    dependencies = Path(sys.executable).resolve().parents[1]
    return next((path for path in (
        dependencies / "native/powershell/pwsh.exe",
        Path(os.environ.get("ProgramFiles", "")) / "PowerShell/7/pwsh.exe",
    ) if path.is_absolute() and path.is_file()), None)


def read_diagnostic(install, expected_port):
    script = Path(__file__).with_name("connection_diagnostic") / "Read-ConnectionDiagnostic.ps1"
    powershell = diagnostic_powershell() if os.name == "nt" else None
    if powershell is None or not script.is_file():
        return None, "UNAVAILABLE"
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-File", str(script),
             "-InstallRoot", str(install), "-ExpectedPort", str(expected_port)],
            cwd=script.parent, stdin=subprocess.DEVNULL, capture_output=True, check=False,
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=12,
        )
    except subprocess.TimeoutExpired:
        return None, "TIMEOUT"
    except OSError:
        return None, "UNAVAILABLE"
    if result.returncode == 3:
        return None, "PORT_MISMATCH"
    if result.returncode:
        if b"about_Execution_Policies" in result.stderr or b"PSSecurityException" in result.stderr:
            return None, "EXECUTION_POLICY"
        return None, "INSTALLATION"
    try:
        if len(result.stdout) > 4096:
            raise ValueError("report too long")
        return safe_report(json.loads(result.stdout.decode("utf-8-sig"))), None
    except (UnicodeError, ValueError):
        return None, "INVALID"


CONNECTION_PREF = "relay-connection-targets.json"
ROLES = {"daily": "日常", "test": "测试"}
REFERENCE_PORTS = {"daily": 18731, "test": 18732}


def relay_port(address):
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{3,4})/?", address.strip())
    if not match or not 1024 <= int(match[1]) <= 65535:
        raise ValueError("INVALID_LOOPBACK_ADDRESS")
    return int(match[1])


def relay_address(port):
    return "" if port is None else f"http://127.0.0.1:{port}"


def read_targets(state):
    try:
        value = json.loads(read_leaf(local_root(state), CONNECTION_PREF, 512))
    except FileNotFoundError:
        return {"activeRole": "daily", "ports": dict.fromkeys(ROLES)}
    if (not isinstance(value, dict) or value.keys() != {"activeRole", "ports"} or
            value["activeRole"] not in ROLES or not isinstance(value["ports"], dict) or
            value["ports"].keys() != ROLES.keys()):
        raise ValueError("INVALID_CONNECTION_PREFERENCES")
    ports = value["ports"]
    for role, port in ports.items():
        if port is not None and (type(port) is not int or not 1024 <= port <= 65535 or
                                 (port in REFERENCE_PORTS.values() and port != REFERENCE_PORTS[role])):
            raise ValueError("INVALID_CONNECTION_PORT")
    if ports["daily"] is not None and ports["daily"] == ports["test"]:
        raise ValueError("ROLES_MUST_USE_DIFFERENT_PORTS")
    return value


def save_target(state, role, port):
    state = local_root(state)
    value = read_targets(state)
    if port in REFERENCE_PORTS.values() and port != REFERENCE_PORTS[role]:
        raise ValueError("WRONG_REFERENCE_PORT")
    if any(port == other for key, other in value["ports"].items() if key != role):
        raise ValueError("DUPLICATE_ROLE_PORT")
    value["ports"][role] = port
    value["activeRole"] = role
    state.mkdir(parents=True, exist_ok=True)
    state = local_root(state)
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=state, delete=False, encoding="ascii") as output:
            temp = Path(output.name)
            json.dump(value, output)
            output.flush()
            os.fsync(output.fileno())
        temp.replace(state / CONNECTION_PREF)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    readback = read_targets(state)
    if readback != value:
        raise ValueError("CONNECTION_PREFERENCES_CHANGED")
    return readback

class ConnectionDiagnostic:
    def __init__(self, window, state):
        self.window = window
        self.state = state
        self.report = None
        self.pending = None
        self.generation = 0
        self.results = SimpleQueue()
        window.title("ONES | Relay 连接与配对")
        window.bind("<Destroy>", self.on_close)
        body = ttk.Frame(window, padding=14)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="工作台连接目标").pack(anchor="w")
        role_row = ttk.Frame(body)
        role_row.pack(fill="x", pady=(4, 10))
        self.role = tk.StringVar(window)
        self.role_buttons = {}
        for role, label in ROLES.items():
            button = ttk.Radiobutton(role_row, text=f"{label}（参考 {REFERENCE_PORTS[role]}）",
                                     variable=self.role, value=role, command=self.select_role)
            button.pack(side="left", padx=(0, 12))
            self.role_buttons[role] = button

        address_row = ttk.Frame(body)
        address_row.pack(fill="x", pady=(0, 8))
        self.address = tk.StringVar(window)
        ttk.Label(address_row, text="Relay 回环地址").pack(side="left", padx=(0, 6))
        self.address_entry = ttk.Entry(address_row, textvariable=self.address, width=28)
        self.address_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.save_button = ttk.Button(address_row, text="保存当前角色", command=self.save)
        self.save_button.pack(side="left")

        buttons = ttk.Frame(body)
        buttons.pack(fill="x")
        self.check_button = ttk.Button(buttons, text="选择 Relay 安装目录并检查", command=self.check)
        self.check_button.pack(side="left", padx=(0, 6))
        self.export_button = ttk.Button(buttons, text="导出脱敏 JSON", command=self.export, state="disabled")
        self.export_button.pack(side="left")
        self.status = tk.StringVar(window)
        ttk.Label(body, textvariable=self.status, justify="left", wraplength=570).pack(fill="x", pady=(8, 12))

        guidance = ttk.LabelFrame(body, padding=8, text="浏览器启停与重新配对")
        guidance.pack(fill="x")
        self.guide = tk.StringVar(window)
        ttk.Label(guidance, textvariable=self.guide, justify="left", wraplength=554).pack(fill="x")
        try:
            self.targets = read_targets(state)
        except (OSError, ValueError, TypeError):
            self.targets = None
            self.status.set("工作台连接设置无法读取，请核对本地设置文件。")
            for widget in (*self.role_buttons.values(), self.address_entry, self.save_button, self.check_button):
                widget.state(["disabled"])
        else:
            self.role.set(self.targets["activeRole"])
            self.select_role()
            self.address.trace_add("write", self.address_changed)

    def select_role(self):
        role = self.role.get()
        self.address.set(relay_address(self.targets["ports"][role]))
        self.guide.set(
            "常用 Chrome：在右上角拼图菜单打开 ONES Browser Bridge，按原连接设置操作。"
            "启用、停用或重载请在 chrome://extensions/ 的对应卡片操作。"
            if role == "daily" else
            "Chrome for Testing：在右上角拼图菜单打开「ONES Browser Bridge (Paired Read Test)」。"
            "首次配对或实例变更时，在弹窗点「确认此测试实例并导出只读回执」。"
            "当前未具备受信的正式 ReadGrant 签发入口，配对未就绪。"
            "启用、停用或重载请在 chrome://extensions/ 的对应卡片操作。"
        )
        self.clear_report("尚未检查当前角色。")

    def clear_report(self, message):
        self.generation += 1
        self.report = None
        self.export_button.state(["disabled"])
        self.status.set(message)

    def address_changed(self, *_):
        self.clear_report("地址已变更。保存当前角色后可检查。" if self.address.get() !=
                          relay_address(self.targets["ports"][self.role.get()]) else "尚未检查当前角色。")

    def on_close(self, event):
        if event.widget is self.window and self.pending is not None:
            self.window.after_cancel(self.pending)
            self.pending = None

    def save(self):
        try:
            port = relay_port(self.address.get())
            self.targets = save_target(self.state, self.role.get(), port)
        except (OSError, ValueError, TypeError) as error:
            messages = {
                "INVALID_LOOPBACK_ADDRESS": "请输入 http://127.0.0.1:端口，端口范围 1024–65535。",
                "WRONG_REFERENCE_PORT": "该参考端口属于另一角色。请选择当前角色的地址。",
                "DUPLICATE_ROLE_PORT": "日常和测试必须使用不同端口。",
            }
            self.clear_report(messages.get(str(error), "连接设置保存后未能校验，请重开读回。"))
            return
        address = relay_address(self.targets["ports"][self.role.get()])
        self.address.set(address)
        self.clear_report(f"{ROLES[self.role.get()]}目标已保存并读回：{address}。尚未检查。")

    def check(self):
        if self.pending is not None:
            return
        port = self.targets["ports"][self.role.get()]
        if port is None or self.address.get() != relay_address(port):
            self.clear_report("请先为当前角色保存有效的回环地址。")
            return
        install = filedialog.askdirectory(parent=self.window, title="选择当前角色的 Relay 安装目录", mustexist=True)
        if not install:
            return
        self.clear_report("正在读取 Relay 连接诊断…")
        request = (self.generation, self.role.get(), port)
        self.check_button.state(["disabled"])
        Thread(target=lambda: self.results.put((request, read_diagnostic(Path(install), port))), daemon=True).start()
        self.pending = self.window.after(40, self.update)

    def update(self):
        try:
            request, (report, error) = self.results.get_nowait()
        except Empty:
            self.pending = self.window.after(40, self.update)
            return
        self.pending = None
        self.check_button.state(["!disabled"])
        role = self.role.get()
        if request != (self.generation, role, self.targets["ports"][role]):
            return
        if error:
            self.status.set(ERROR_LABELS[error])
            return
        if report["relayConfiguredPort"] != request[2]:
            self.status.set(ERROR_LABELS["PORT_MISMATCH"])
            return
        self.report = report
        relay = report["relayVersionObserved"] or "未知"
        bridge = report["bridgeVersionObserved"] or "未知"
        heartbeats = report["freshExecutorCount"]
        pairing = "只读配对：安装包未包含"
        if report.get("readOnlyPairingBlocker") == "BLOCKED_NO_TRUSTED_ISSUER":
            pairing = "只读配对：缺少受信的正式 ReadGrant 签发入口，当前不可配对"
        self.status.set("\n".join((
            f"Relay {report['relayAddress']} · {RELAY_LABELS[report['relayStatus']]}",
            f"Bridge 端口 {report['bridgePort']} · {PORT_LABELS[report['relayPortAgreement']]}",
            f"Relay 版本 {relay}（预期 {report['relayVersionExpected']}）",
            f"Bridge 版本 {bridge}（预期 {report['bridgeVersionExpected']}）",
            f"当前心跳 {heartbeats if heartbeats is not None else '未知'} · {EXECUTOR_LABELS[report['executorStatus']]}",
            "扩展启用：未知 · 站点授权：未知",
            pairing,
            "正式写入：关闭（HOLD_WRITER_FIX）",
        )))
        self.export_button.configure(state="normal")

    def export(self):
        if self.report is None:
            return
        name = filedialog.asksaveasfilename(
            parent=self.window, title="导出脱敏连接诊断", initialfile="ones-connection-diagnostic.json",
            defaultextension=".json", filetypes=[("JSON", "*.json")],
        )
        if name:
            try:
                Path(name).write_text(json.dumps(self.report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except OSError:
                self.status.set("导出失败。可另选保存位置。")
