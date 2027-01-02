#!/usr/bin/env python3
"""Read-only diagnostics for the Manara agent host."""

from __future__ import annotations

import argparse
import glob
import ipaddress
import json
import os
import pwd
import re
import resource
import selectors
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

USER = "ukg"
try:
    HOME = Path(pwd.getpwnam(USER).pw_dir)
except KeyError:
    HOME = Path("/home/ukg")

PROFILE_BIN = Path(f"/etc/profiles/per-user/{USER}/bin")
LOCAL_BIN = HOME / ".local" / "bin"
BAD_LOCAL_BIN = LOCAL_BIN / "bin"

T3_PATH_TOOLS = [
    "rg",
    "fd",
    "jq",
    "gh",
    "uv",
    "python3",
    "just",
    "tmux",
    "file",
    "sqlite3",
    "make",
    "gcc",
    "import",
    "bun",
]

MIN_FREE_BYTES = 5 * 1024**3

STATUS_OK = "OK"
STATUS_WARN = "WARN"
STATUS_FAIL = "FAIL"
STATUS_RANK = {STATUS_OK: 0, STATUS_WARN: 1, STATUS_FAIL: 2}

KNOWN_DEV_PORTS = {3773, 5999, 6868, 8384, 22000}
DEV_PROCESS_RE = re.compile(
    r"^(?:node|nodejs|next-server|next|vite|bun|deno|python[0-9.]*|uvicorn|gunicorn|flask|streamlit)(?:\s|$)",
    re.IGNORECASE,
)


def run(args: list[str], *, env: dict[str, str] | None = None, timeout: float = 10.0):
    try:
        completed = subprocess.run(
            args,
            capture_output=True,
            text=True,
            errors="replace",
            env=env,
            timeout=timeout,
            check=False,
        )
        return completed.returncode, completed.stdout, completed.stderr
    except FileNotFoundError as exc:
        return 127, "", f"command not found: {args[0]} ({exc})"
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return 124, stdout, f"timed out after {timeout:g}s: {' '.join(args)}; {stderr}".strip()
    except OSError as exc:
        return 126, "", str(exc)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def summarize(text: str, limit: int = 180) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def parse_environment_tokens(text: str) -> dict[str, str]:
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    values: dict[str, str] = {}
    for token in tokens:
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        values[key] = value
    return values


_t3_env_cache: dict[str, str] | None = None


def t3_environment() -> tuple[dict[str, str] | None, str]:
    global _t3_env_cache
    if _t3_env_cache is not None:
        return _t3_env_cache, ""
    rc, out, err = run(["systemctl", "show", "t3code", "-p", "Environment", "--value"])
    if rc != 0:
        rc, out, err = run(["systemctl", "show", "t3code", "-p", "Environment"])
        if rc != 0:
            return None, summarize(err or out or "systemctl show t3code failed")
        lines = [
            line.split("=", 1)[1]
            for line in out.splitlines()
            if line.startswith("Environment=")
        ]
        out = " ".join(lines)
    env = parse_environment_tokens(out.strip())
    _t3_env_cache = env
    return env, ""


def check_shell_t3_path() -> tuple[bool, str]:
    env, error = t3_environment()
    if env is None:
        return False, error
    path = env.get("PATH", "")
    if not path:
        return False, "t3code Environment has no PATH"
    entries = path.split(":")
    missing = [str(item) for item in (PROFILE_BIN, LOCAL_BIN) if str(item) not in entries]
    forbidden = str(BAD_LOCAL_BIN) in entries
    problems = []
    if missing:
        problems.append(f"missing {', '.join(missing)}")
    if forbidden:
        problems.append(f"contains forbidden {BAD_LOCAL_BIN}")
    if problems:
        return False, "; ".join(problems)
    return True, f"{PROFILE_BIN} and {LOCAL_BIN} present; {BAD_LOCAL_BIN} absent"


def check_shell_tools() -> tuple[bool, str]:
    env, error = t3_environment()
    if env is None:
        return False, error
    path = env.get("PATH", "")
    if not path:
        return False, "t3code Environment has no PATH to probe"
    missing = []
    found = []
    for tool in T3_PATH_TOOLS:
        rc, out, err = run(
            ["env", "-i", f"PATH={path}", "sh", "-c", f"command -v {tool}"],
            timeout=5.0,
        )
        if rc == 0 and out.strip():
            found.append(tool)
        else:
            missing.append(tool)
    if missing:
        return False, f"{len(found)}/{len(T3_PATH_TOOLS)} present; missing {', '.join(missing)}"
    return True, f"all {len(T3_PATH_TOOLS)} tools present in t3code PATH"


def check_services_core() -> tuple[bool, str]:
    problems = []
    details = []
    for unit in ("t3code.service", "tailscaled.service"):
        rc, out, err = run(["systemctl", "is-active", unit])
        state = first_line(out) or "unknown"
        if rc != 0 or state != "active":
            problems.append(f"{unit}={state}" + (f" ({summarize(err)})" if err.strip() else ""))
        else:
            details.append(f"{unit}=active")
    rc, out, err = run(["tailscale", "serve", "status"], timeout=10.0)
    if rc != 0:
        problems.append(f"tailscale serve status failed: {summarize(err or out)}")
    else:
        details.append("tailscale serve status ok")
    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(details)


def systemd_config_text(name: str) -> str:
    rc, out, err = run(["systemd-analyze", "cat-config", f"systemd/{name}"], timeout=10.0)
    if rc == 0 and out.strip():
        return out
    path = Path("/etc/systemd") / name
    if path.exists():
        try:
            return read_text(path)
        except OSError:
            pass
    return ""


def parse_systemd_ini(text: str) -> dict[str, dict[str, str]]:
    config: dict[str, dict[str, str]] = {}
    section: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            config.setdefault(section, {})
            continue
        if section is None or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        try:
            value = shlex.split(value)[0] if value else ""
        except ValueError:
            pass
        config[section][key.strip()] = value
    return config


def check_sleep_disabled() -> tuple[bool, str]:
    problems = []
    details = []

    logind = parse_systemd_ini(systemd_config_text("logind.conf")).get("Login", {})
    for key in ("HandleLidSwitch", "HandleLidSwitchDocked", "HandleLidSwitchExternalPower"):
        value = logind.get(key, "").lower()
        if value != "ignore":
            problems.append(f"logind {key}={value or 'unset'}")
    idle = logind.get("IdleAction", "").lower()
    if idle != "ignore":
        problems.append(f"logind IdleAction={idle or 'unset'}")
    if not problems:
        details.append("logind lid/idle ignored")

    sleep = parse_systemd_ini(systemd_config_text("sleep.conf")).get("Sleep", {})
    false_values = {"0", "no", "false", "off"}
    for key in ("AllowSuspend", "AllowHibernation", "AllowSuspendThenHibernate", "AllowHybridSleep"):
        value = sleep.get(key, "").lower()
        if value not in false_values:
            problems.append(f"sleep {key}={value or 'unset'}")
    if not any(p.startswith("sleep ") for p in problems):
        details.append("all sleep states disabled")

    settings_path = HOME / ".t3" / "userdata" / "settings.json"
    try:
        settings = json.loads(read_text(settings_path))
        if settings.get("keepAwakeWhileAgentsWork") is not False:
            problems.append(
                f"keepAwakeWhileAgentsWork={settings.get('keepAwakeWhileAgentsWork', 'unset')}"
            )
        else:
            details.append("keepAwakeWhileAgentsWork=false")
    except FileNotFoundError:
        problems.append(f"missing {settings_path}")
    except (OSError, json.JSONDecodeError) as exc:
        problems.append(f"cannot read {settings_path}: {exc}")

    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(details)


def read_int_file(path: Path) -> int | None:
    try:
        return int(read_text(path).strip())
    except (OSError, ValueError):
        return None


def systemd_duration_seconds(value: str) -> float | None:
    text = value.strip().lower()
    if not text:
        return None
    if text in ("0", "0s", "0us", "0ms"):
        return 0.0
    if text in ("infinity", "inf"):
        return None
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([a-z]*)", text)
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2) or "us"
    multipliers = {
        "us": 1e-6,
        "usec": 1e-6,
        "ms": 1e-3,
        "msec": 1e-3,
        "s": 1.0,
        "sec": 1.0,
        "second": 1.0,
        "seconds": 1.0,
        "m": 60.0,
        "min": 60.0,
        "minute": 60.0,
        "minutes": 60.0,
        "h": 3600.0,
        "hr": 3600.0,
        "hour": 3600.0,
        "hours": 3600.0,
        "d": 86400.0,
        "day": 86400.0,
        "days": 86400.0,
    }
    multiplier = multipliers.get(unit)
    if multiplier is None:
        return None
    return number * multiplier


def check_watchdog_kernel() -> tuple[bool, str]:
    problems = []
    details = []

    panic = read_int_file(Path("/proc/sys/kernel/panic"))
    if panic is None or panic <= 0:
        problems.append(f"kernel.panic={panic if panic is not None else 'unreadable'}")
    else:
        details.append(f"kernel.panic={panic}")

    panic_on_oops = read_int_file(Path("/proc/sys/kernel/panic_on_oops"))
    if panic_on_oops != 1:
        problems.append(
            f"kernel.panic_on_oops={panic_on_oops if panic_on_oops is not None else 'unreadable'}"
        )
    else:
        details.append("kernel.panic_on_oops=1")

    watchdog_dev = Path("/dev/watchdog0")
    if not watchdog_dev.exists():
        problems.append("/dev/watchdog0 missing")
    else:
        details.append("/dev/watchdog0 present")

    rc, out, err = run(["systemctl", "show", "-p", "RuntimeWatchdogUSec", "--value"])
    value = first_line(out)
    seconds = systemd_duration_seconds(value) if rc == 0 else None
    if rc != 0:
        problems.append(f"systemctl show RuntimeWatchdogUSec failed: {summarize(err or out)}")
    elif seconds is None or seconds <= 0:
        problems.append(f"RuntimeWatchdogUSec={value or 'unset'}")
    else:
        details.append(f"RuntimeWatchdogUSec={value}")

    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(details)


def parse_limit_value(value: str) -> int | None:
    text = value.strip()
    if not text:
        return None
    if text.lower() in ("infinity", "unlimited"):
        return sys.maxsize
    first = text.split(":", 1)[0].strip()
    try:
        return int(first)
    except ValueError:
        return None


def check_limits_system() -> tuple[bool, str]:
    problems = []
    details = []

    sysctls = [
        ("fs.inotify.max_user_watches", "/proc/sys/fs/inotify/max_user_watches", 524288),
        ("fs.inotify.max_user_instances", "/proc/sys/fs/inotify/max_user_instances", 1024),
        ("vm.max_map_count", "/proc/sys/vm/max_map_count", 1048576),
    ]
    for name, path, minimum in sysctls:
        value = read_int_file(Path(path))
        if value is None or value < minimum:
            problems.append(f"{name}={value if value is not None else 'unreadable'} (<{minimum})")
        else:
            details.append(f"{name}={value}")

    soft_nofile, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft_nofile != resource.RLIM_INFINITY and soft_nofile < 65536:
        problems.append(f"ulimit -Sn={soft_nofile} (<65536)")
    else:
        details.append(
            f"ulimit -Sn={'infinity' if soft_nofile == resource.RLIM_INFINITY else soft_nofile}"
        )

    rc, out, err = run(["systemctl", "show", "-p", "DefaultLimitNOFILE", "--value"])
    if rc == 0 and out.strip():
        default_limit_text = first_line(out)
    else:
        manager = parse_systemd_ini(systemd_config_text("system.conf")).get("Manager", {})
        default_limit_text = manager.get("DefaultLimitNOFILE", "")
        if not default_limit_text:
            problems.append(
                f"DefaultLimitNOFILE unreadable: {summarize(err or out or 'not configured')}"
            )
    if default_limit_text:
        default_limit = parse_limit_value(default_limit_text)
        if default_limit is None or default_limit < 65536:
            problems.append(f"DefaultLimitNOFILE={default_limit_text} (<65536)")
        else:
            details.append(f"DefaultLimitNOFILE={default_limit_text}")

    user_manager = parse_systemd_ini(systemd_config_text("user.conf")).get("Manager", {})
    if "DefaultLimitNOFILE" in user_manager:
        user_limit_text = user_manager["DefaultLimitNOFILE"]
        user_limit = parse_limit_value(user_limit_text)
        if user_limit is None or user_limit < 65536:
            problems.append(f"user DefaultLimitNOFILE={user_limit_text} (<65536)")
        else:
            details.append(f"user DefaultLimitNOFILE={user_limit_text}")
    else:
        details.append("user DefaultLimitNOFILE unset")

    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(details)


def check_sandbox_bwrap() -> tuple[bool, str]:
    rc, out, err = run(["bwrap", "--ro-bind", "/", "/", "true"], timeout=10.0)
    if rc == 0:
        return True, "bwrap --ro-bind / / true succeeded"
    message = summarize(err or out or f"exit {rc}")
    return False, f"bwrap failed (exit {rc}): {message}"


def read_pam_environment() -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = read_text(Path("/etc/pam/environment"))
    except OSError:
        return values
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = shlex.split(line)
        if not parts:
            continue
        key = parts[0]
        if len(parts) == 1:
            values[key] = ""
        else:
            value = parts[1]
            if value.upper().startswith("DEFAULT="):
                value = value.split("=", 1)[1]
            values[key] = value.strip('"')
    return values


def resolve_nix_ld() -> tuple[str, str]:
    value = os.environ.get("NIX_LD", "").strip()
    if value:
        return value, "environment"
    pam = read_pam_environment()
    if pam.get("NIX_LD"):
        return pam["NIX_LD"], "/etc/pam/environment"
    uid = os.getuid()
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    rc, out, err = run(["systemctl", "--user", "show-environment"], env=env, timeout=5.0)
    if rc == 0:
        for line in out.splitlines():
            if line.startswith("NIX_LD="):
                return line.split("=", 1)[1].strip(), "user manager environment"
    return "", ""


def find_chrome_binary() -> Path | None:
    candidates: list[Path] = []
    patterns = [
        HOME / ".t3" / "tools" / "chrome-headless-shell" / "*" / "*" / "chrome-headless-shell",
        HOME / ".agent-browser" / "browsers" / "chrome-*" / "chrome",
        HOME / ".cache" / "ms-playwright" / "chromium-*" / "chrome-linux*" / "chrome",
        HOME / ".cache" / "ms-playwright" / "chromium_headless_shell-*" / "chrome-linux*" / "headless_shell",
    ]
    for pattern in patterns:
        for item in glob.glob(str(pattern)):
            path = Path(item)
            if path.is_file() and os.access(path, os.X_OK):
                candidates.append(path)
    if not candidates:
        for name in ("chrome-headless-shell", "chromium", "google-chrome", "chrome"):
            found = shutil.which(name)
            if found:
                return Path(found)
        return None
    candidates.sort(key=lambda p: (str(p.parent), str(p)), reverse=True)
    return candidates[0]


def check_sandbox_nix_ld() -> tuple[bool, str]:
    problems = []
    details = []

    nix_ld, source = resolve_nix_ld()
    if not nix_ld:
        problems.append("NIX_LD not set")
    else:
        nix_ld_path = Path(nix_ld)
        if not nix_ld_path.exists():
            problems.append(f"NIX_LD={nix_ld} does not exist")
        else:
            details.append(f"NIX_LD={nix_ld} ({source})")

    chrome = find_chrome_binary()
    if chrome is None:
        problems.append("no headless chrome/chromium binary found")
    else:
        child_env = os.environ.copy()
        if nix_ld and not child_env.get("NIX_LD"):
            child_env["NIX_LD"] = nix_ld
        if not child_env.get("NIX_LD_LIBRARY_PATH"):
            pam = read_pam_environment()
            if pam.get("NIX_LD_LIBRARY_PATH"):
                child_env["NIX_LD_LIBRARY_PATH"] = pam["NIX_LD_LIBRARY_PATH"]
        rc, out, err = run([str(chrome), "--version"], env=child_env, timeout=15.0)
        version = first_line(out) or first_line(err)
        if rc != 0:
            problems.append(
                f"{chrome} --version failed (exit {rc}): {summarize(err or out)}"
            )
        else:
            details.append(f"{chrome.name} --version: {summarize(version, 80)}")

    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(details)


def listeners_on_port(port: int) -> tuple[list[str] | None, str]:
    rc, out, err = run(["ss", "-ltnH"], timeout=10.0)
    if rc != 0:
        return None, summarize(err or out or f"ss exit {rc}")
    addresses: list[str] = []
    for line in out.splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        local = fields[3]
        if local.startswith("["):
            address, sep, port_text = local.rpartition("]:")
            if not sep:
                continue
            address = address[1:]
        else:
            address, sep, port_text = local.rpartition(":")
            if not sep:
                continue
        if port_text == str(port):
            addresses.append(address)
    return addresses, ""


TAILSCALE_V4 = ipaddress.ip_network("100.64.0.0/10")
TAILSCALE_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


def is_loopback(address: str) -> bool:
    address = address.split("%", 1)[0]
    if address in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        return True
    return address.startswith("127.")


def is_tailscale(address: str) -> bool:
    raw = address.split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv4Address):
        return ip in TAILSCALE_V4
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped in TAILSCALE_V4
    return ip in TAILSCALE_V6


def check_loopback_port(port: int, allow_tailscale: bool = False) -> tuple[bool, str]:
    addresses, error = listeners_on_port(port)
    if addresses is None:
        return False, f"ss failed: {error}"
    if not addresses:
        return False, f"port {port} is not listening"
    if not any(is_loopback(address) for address in addresses):
        return False, f"port {port} is not listening on loopback ({', '.join(sorted(set(addresses)))})"
    bad = [
        address
        for address in addresses
        if not is_loopback(address) and not (allow_tailscale and is_tailscale(address))
    ]
    if bad:
        scope = "non-loopback/non-tailscale" if allow_tailscale else "non-loopback"
        return False, f"port {port} listening on {scope} {', '.join(sorted(set(bad)))}"
    return True, f"{port} on {', '.join(sorted(set(addresses)))}"


def check_screen_vnc() -> tuple[bool, str]:
    problems = []
    details = []
    ok, detail = check_loopback_port(5999, allow_tailscale=True)
    if not ok:
        problems.append(detail)
    else:
        details.append(detail)
    vncpasswd = HOME / ".config" / "t3os" / "vncpasswd"
    try:
        size = vncpasswd.stat().st_size
        if not vncpasswd.is_file() or size <= 0:
            problems.append(f"{vncpasswd} is empty or not a file")
        else:
            details.append(f"{vncpasswd} present ({size} bytes)")
    except FileNotFoundError:
        problems.append(f"missing {vncpasswd}")
    except OSError as exc:
        problems.append(f"cannot stat {vncpasswd}: {exc}")
    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(details)


def check_screen_spaces() -> tuple[bool, str]:
    socket_path = Path("/tmp/t3os-spaces/ctl.sock")
    if not socket_path.exists():
        return False, f"missing {socket_path}"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(2.0)
            sock.connect(str(socket_path))
            sock.sendall(json.dumps({"op": "list"}).encode() + b"\n")
            data = b""
            deadline = time.monotonic() + 4.0
            while len(data) < 1024 * 1024 and time.monotonic() < deadline:
                remaining = max(0.05, deadline - time.monotonic())
                sock.settimeout(remaining)
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    break
                if not chunk:
                    break
                data += chunk
                try:
                    json.loads(data.decode("utf-8", errors="replace"))
                    break
                except json.JSONDecodeError:
                    continue
    except OSError as exc:
        return False, f"ctl.sock query failed: {exc}"
    text = data.decode("utf-8", errors="replace").strip()
    if not text:
        return False, "ctl.sock returned no data"
    try:
        response = json.loads(text)
    except json.JSONDecodeError as exc:
        return False, f"ctl.sock returned invalid JSON: {exc}; {summarize(text)}"
    if isinstance(response, dict):
        if response.get("error") is not None:
            return False, f"ctl.sock error: {summarize(str(response['error']))}"
        if response.get("ok") is False:
            return False, f"ctl.sock reported failure: {summarize(text)}"
    return True, f"ctl.sock list ok: {summarize(json.dumps(response), 120)}"


def command_from_entry(entry) -> tuple[list[str], dict[str, str]] | None:
    if isinstance(entry, str):
        try:
            parts = shlex.split(entry)
        except ValueError:
            parts = [entry]
        return (parts, {}) if parts else None
    if not isinstance(entry, dict):
        return None
    raw_command = entry.get("command") or entry.get("cmd") or entry.get("binary")
    if isinstance(raw_command, str):
        try:
            parts = shlex.split(raw_command)
        except ValueError:
            parts = [raw_command]
    elif isinstance(raw_command, list):
        parts = [str(item) for item in raw_command]
    elif raw_command is None:
        parts = []
    else:
        parts = [str(raw_command)]
    raw_args = entry.get("args")
    if isinstance(raw_args, list):
        parts.extend(str(item) for item in raw_args)
    elif isinstance(raw_args, str):
        try:
            parts.extend(shlex.split(raw_args))
        except ValueError:
            parts.append(raw_args)
    if not parts:
        return None
    env: dict[str, str] = {}
    raw_env = entry.get("environment") or entry.get("env") or {}
    if isinstance(raw_env, dict):
        env = {str(key): str(value) for key, value in raw_env.items()}
    return parts, env


def find_desktop_mcp() -> tuple[list[str] | None, dict[str, str], str]:
    found = shutil.which("desktop-mcp")
    if found:
        return [found], {}, "PATH"

    config_path = HOME / ".config" / "opencode" / "opencode.json"
    try:
        config = json.loads(read_text(config_path))
    except FileNotFoundError:
        return None, {}, f"not on PATH and {config_path} is missing"
    except (OSError, json.JSONDecodeError) as exc:
        return None, {}, f"not on PATH and {config_path} is unreadable: {exc}"

    visited: set[int] = set()

    def search(value):
        if isinstance(value, (dict, list)):
            if id(value) in visited:
                return None
            visited.add(id(value))
        if isinstance(value, dict):
            for key, item in value.items():
                if "desktop-mcp" in str(key).lower():
                    command = command_from_entry(item)
                    if command is not None:
                        return command
            for item in value.values():
                result = search(item)
                if result is not None:
                    return result
            command = command_from_entry(value)
            if command is not None:
                tokens = command[0]
                if any("desktop-mcp" in token.lower() for token in tokens):
                    return command
        elif isinstance(value, list):
            for item in value:
                result = search(item)
                if result is not None:
                    return result
        return None

    result = search(config)
    if result is None:
        return None, {}, f"not on PATH and no desktop-mcp entry in {config_path}"
    parts, env = result
    executable = parts[0]
    if "/" not in executable:
        resolved = shutil.which(executable)
        if resolved:
            parts[0] = resolved
    return parts, env, str(config_path)


def send_jsonrpc(stream, payload: dict) -> None:
    stream.write((json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8"))
    stream.flush()


def read_jsonrpc_response(proc: subprocess.Popen, request_id: int, timeout: float):
    assert proc.stdout is not None
    selector = selectors.DefaultSelector()
    fd = proc.stdout.fileno()
    selector.register(fd, selectors.EVENT_READ)
    buffer = b""
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            remaining = max(0.0, deadline - time.monotonic())
            events = selector.select(remaining)
            if not events:
                break
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                raw_line, buffer = buffer.split(b"\n", 1)
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                if isinstance(message, dict) and message.get("id") == request_id:
                    return message
        if buffer.strip():
            try:
                message = json.loads(buffer.decode("utf-8", errors="replace"))
                if isinstance(message, dict) and message.get("id") == request_id:
                    return message
            except json.JSONDecodeError:
                pass
        return None
    finally:
        selector.close()


def check_screen_desktop_mcp() -> tuple[bool, str]:
    parts, extra_env, source = find_desktop_mcp()
    if parts is None:
        return False, f"desktop-mcp not found: {source}"
    env = os.environ.copy()
    env.update(extra_env)
    try:
        proc = subprocess.Popen(
            parts,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except OSError as exc:
        return False, f"failed to start desktop-mcp ({' '.join(parts)}): {exc}"
    try:
        assert proc.stdin is not None
        assert proc.stdout is not None
        assert proc.stderr is not None
        send_jsonrpc(
            proc.stdin,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "manara-doctor", "version": "1.0.0"},
                },
            },
        )
        initialize = read_jsonrpc_response(proc, 1, 12.0)
        if initialize is None:
            return False, "desktop-mcp did not answer initialize"
        if "error" in initialize:
            return False, f"desktop-mcp initialize error: {summarize(str(initialize['error']))}"
        send_jsonrpc(
            proc.stdin,
            {
                "jsonrpc": "2.0",
                "method": "notifications/initialized",
                "params": {},
            },
        )
        send_jsonrpc(
            proc.stdin,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/list",
                "params": {},
            },
        )
        tools_response = read_jsonrpc_response(proc, 2, 12.0)
        if tools_response is None:
            return False, "desktop-mcp did not answer tools/list"
        if "error" in tools_response:
            return False, f"desktop-mcp tools/list error: {summarize(str(tools_response['error']))}"
        result = tools_response.get("result")
        tools = result.get("tools", []) if isinstance(result, dict) else []
        names = [
            str(tool.get("name"))
            for tool in tools
            if isinstance(tool, dict) and tool.get("name")
        ]
        if "screenshot" not in names:
            return False, f"desktop-mcp ({source}) lacks screenshot tool; tools={names}"
        return True, f"desktop-mcp ({source}) tools/list has screenshot ({len(names)} tools)"
    finally:
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1.0)


def mount_fstype(path: Path) -> str | None:
    rc, out, err = run(["findmnt", "-no", "FSTYPE", "--target", str(path)], timeout=5.0)
    if rc == 0:
        value = first_line(out)
        if value:
            return value
    mount_point = str(path)
    try:
        for line in read_text(Path("/proc/self/mountinfo")).splitlines():
            fields = line.split()
            if len(fields) < 7 or fields[4] != mount_point:
                continue
            if "-" in fields:
                dash = fields.index("-")
                if dash + 1 < len(fields):
                    return fields[dash + 1]
    except OSError:
        pass
    try:
        for line in read_text(Path("/proc/mounts")).splitlines():
            fields = line.split()
            if len(fields) >= 3 and fields[1] == mount_point:
                return fields[2]
    except OSError:
        pass
    return None


def check_storage_mounts() -> tuple[bool, str]:
    problems = []
    details = []
    for mount in (Path("/tmp"), Path("/home"), Path("/var/tmp")):
        if not mount.is_dir():
            problems.append(f"{mount} missing")
            continue
        fstype = mount_fstype(mount)
        if fstype is None:
            problems.append(f"{mount} filesystem type unreadable")
        elif fstype == "tmpfs":
            problems.append(f"{mount} is tmpfs")
        elif fstype != "bcachefs":
            problems.append(f"{mount} filesystem is {fstype}, expected bcachefs")
        try:
            stats = os.statvfs(mount)
            free_bytes = stats.f_bavail * stats.f_frsize
        except OSError as exc:
            problems.append(f"{mount} statvfs failed: {exc}")
            continue
        free_gib = free_bytes / (1024**3)
        if free_bytes < MIN_FREE_BYTES:
            problems.append(f"{mount} free {free_gib:.1f} GiB (<5 GiB)")
        if fstype is not None and fstype != "tmpfs":
            details.append(f"{mount} {fstype} {free_gib:.1f} GiB free")
    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(details)


def nftables_rules_text() -> str:
    rc, out, err = run(["systemctl", "cat", "nftables.service"], timeout=10.0)
    if rc == 0:
        candidates = re.findall(r"(/nix/store/[^\s\"']*nftables-rules)", out)
        for candidate in candidates:
            try:
                text = read_text(Path(candidate))
                if text.strip():
                    return text
            except OSError:
                continue
        if "table inet nixos-fw" in out:
            return out
    for candidate in (Path("/etc/nftables.conf"), Path("/run/current-system/etc/nftables.conf")):
        try:
            text = read_text(candidate)
            if text.strip():
                return text
        except OSError:
            continue
    rc, out, err = run(["nft", "list", "ruleset"], timeout=5.0)
    if rc == 0:
        return out
    return ""


def check_firewall_tailscale() -> tuple[bool, str]:
    problems = []
    details = []

    rc, out, err = run(["systemctl", "is-active", "nftables.service"])
    nft_state = first_line(out) or "unknown"
    if rc != 0 or nft_state not in ("active", "exited"):
        problems.append(f"nftables.service={nft_state}")
    else:
        details.append("nftables.service active")

    rules = nftables_rules_text()
    if not rules:
        problems.append("firewall rules unreadable")
    elif not re.search(r'iifname\s+(?:"tailscale0"|\{[^}]*"tailscale0"[^}]*\})', rules):
        problems.append("tailscale0 is not trusted in firewall rules")
    else:
        details.append("tailscale0 trusted")

    for port, allow_tailscale in ((3773, False), (5999, True)):
        ok, detail = check_loopback_port(port, allow_tailscale=allow_tailscale)
        if not ok:
            problems.append(detail)
        else:
            details.append(detail)

    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(details)


def check_manifest_agents() -> tuple[bool, str]:
    base = HOME / ".agents" / "AGENTS.md"
    exact_targets = [
        HOME / ".gemini" / "AGENTS.md",
        HOME / ".grok" / "AGENTS.md",
    ]
    prefix_targets = [
        HOME / ".config" / "opencode" / "AGENTS.md",
    ]
    problems = []
    try:
        base_bytes = base.read_bytes()
        if not base_bytes.strip():
            problems.append(f"{base} is empty")
    except FileNotFoundError:
        problems.append(f"missing {base}")
        return False, "; ".join(problems)
    except OSError as exc:
        return False, f"cannot read {base}: {exc}"

    for target in exact_targets:
        try:
            target_bytes = target.read_bytes()
        except FileNotFoundError:
            problems.append(f"missing {target}")
            continue
        except OSError as exc:
            problems.append(f"cannot read {target}: {exc}")
            continue
        if target_bytes != base_bytes:
            problems.append(f"{target} differs from {base}")

    for target in prefix_targets:
        try:
            target_bytes = target.read_bytes()
        except FileNotFoundError:
            problems.append(f"missing {target}")
            continue
        except OSError as exc:
            problems.append(f"cannot read {target}: {exc}")
            continue
        if not target_bytes.startswith(base_bytes):
            problems.append(f"{target} does not start with {base}")

    if problems:
        return False, "; ".join(problems)
    return True, "all AGENTS.md manifests present and matching"


def normalize_result(result: tuple[bool | str, str]) -> tuple[str, str]:
    status, detail = result
    if isinstance(status, bool):
        return (STATUS_OK if status else STATUS_FAIL), str(detail)
    text = str(status).strip().upper()
    if text in STATUS_RANK:
        return text, str(detail)
    if text in ("PASS", "PASSED"):
        return STATUS_OK, str(detail)
    raise ValueError(f"unknown check status: {status!r}")


def worse_status(current: str, candidate: str) -> str:
    return candidate if STATUS_RANK[candidate] > STATUS_RANK[current] else current


def check_kernel_health() -> tuple[str, str]:
    marker = Path("/run/manara-kernel-error")
    try:
        text = read_text(marker)
    except FileNotFoundError:
        return STATUS_OK, f"{marker} absent"
    except OSError as exc:
        return STATUS_FAIL, f"cannot read {marker}: {exc}"
    content = text.strip()
    if content:
        return STATUS_FAIL, f"{marker}: {summarize(content, 400)}"
    return STATUS_OK, f"{marker} present but empty"


def check_jobs_oom() -> tuple[str, str]:
    status = STATUS_OK
    issues = []
    kernel_cmd = [
        "journalctl",
        "--since",
        "30 days ago",
        "--no-pager",
        "-q",
        "-o",
        "cat",
        "_TRANSPORT=kernel",
    ]
    rc, kernel_out, kernel_err = run(kernel_cmd, timeout=25.0)
    if rc != 0:
        issues.append(
            f"kernel journal unavailable: {summarize(kernel_err or kernel_out or f'journalctl exit {rc}')}"
        )
        kernel_out = ""
    oomd_cmd = [
        "journalctl",
        "--since",
        "30 days ago",
        "--no-pager",
        "-q",
        "-o",
        "cat",
        "-u",
        "systemd-oomd",
    ]
    oomd_rc, oomd_out, oomd_err = run(oomd_cmd, timeout=25.0)
    if oomd_rc != 0:
        issues.append(
            f"systemd-oomd journal unavailable: {summarize(oomd_err or oomd_out or f'journalctl exit {oomd_rc}')}"
        )
        oomd_out = ""

    kernel_oom = len(re.findall(r"out of memory:\s*killed", kernel_out, re.IGNORECASE))
    oomd_kills = sum(
        1 for line in oomd_out.splitlines() if re.search(r"\bkilled\b", line, re.IGNORECASE)
    )
    total_kills = kernel_oom + oomd_kills
    stalls = re.findall(
        r"blocked(?: in I/O wait)? for more than (\d+) seconds",
        kernel_out,
        re.IGNORECASE,
    )
    if total_kills:
        status = worse_status(status, STATUS_FAIL)
        issues.append(
            f"{total_kills} OOM kills in 30 days (kernel={kernel_oom}, systemd-oomd={oomd_kills})"
        )
    if stalls:
        status = worse_status(status, STATUS_WARN)
        longest = max(int(seconds) for seconds in stalls)
        issues.append(f"{len(stalls)} blocked-task warnings, longest {longest}s")
    if any("journal unavailable" in issue for issue in issues):
        status = worse_status(status, STATUS_WARN)
    if not issues:
        return STATUS_OK, "no OOM kills or blocked tasks in 30 days"
    return status, "; ".join(issues)


def check_storage_usage() -> tuple[str, str]:
    status = STATUS_OK
    details = []
    paths = [
        Path("/"),
        Path("/home"),
        HOME / ".cache",
        Path("/tmp"),
        HOME / ".t3",
    ]
    for path in paths:
        if not path.is_dir():
            continue
        try:
            usage = shutil.disk_usage(path)
        except OSError as exc:
            status = worse_status(status, STATUS_WARN)
            details.append(f"{path} usage unreadable: {exc}")
            continue
        if usage.total <= 0:
            continue
        used_pct = 100.0 * (usage.total - usage.free) / usage.total
        free_gib = usage.free / (1024**3)
        details.append(f"{path} {used_pct:.0f}% used, {free_gib:.1f} GiB free")
        if used_pct >= 90:
            status = worse_status(status, STATUS_FAIL)
        elif used_pct >= 80:
            status = worse_status(status, STATUS_WARN)

    src = HOME / "src"
    if src.is_dir():
        deadline = time.monotonic() + 10.0
        packs = []
        scan_timed_out = False
        for dirpath, dirs, _ in os.walk(src):
            if time.monotonic() > deadline:
                scan_timed_out = True
                break
            if ".git" in dirs:
                pack_dir = Path(dirpath) / ".git" / "objects" / "pack"
                for pack in pack_dir.glob("tmp_pack_*"):
                    try:
                        info = pack.stat()
                    except OSError:
                        continue
                    packs.append((pack, info.st_size))
                dirs.remove(".git")
            dirs[:] = [
                d
                for d in dirs
                if d != "node_modules"
                and d != ".git"
                and not os.path.islink(os.path.join(dirpath, d))
            ]
        if packs:
            status = worse_status(status, STATUS_WARN)
            total_mib = sum(size for _, size in packs) / (1024**2)
            details.append(
                f"{len(packs)} leftover tmp_pack_* under {src} ({total_mib:.1f} MiB)"
            )
        if scan_timed_out:
            details.append("tmp_pack scan timed out")

    return status, "; ".join(details) if details else "no storage paths checked"


def meminfo_bytes(key: str) -> int | None:
    try:
        text = read_text(Path("/proc/meminfo"))
    except OSError:
        return None
    match = re.search(rf"^{re.escape(key)}:\s*(\d+)\s*kB", text, re.MULTILINE)
    if not match:
        return None
    return int(match.group(1)) * 1024


def parse_dmi_table_memory(data: bytes) -> int:
    total = 0
    offset = 0
    while offset + 4 <= len(data):
        structure_type = data[offset]
        length = data[offset + 1]
        if structure_type == 127:
            break
        if length < 4 or offset + length > len(data):
            break
        if structure_type == 17 and length >= 0x0E:
            size = int.from_bytes(data[offset + 0x0C : offset + 0x0E], "little")
            if size == 0x7FFF and length >= 0x20:
                extended = int.from_bytes(
                    data[offset + 0x1C : offset + 0x20], "little"
                ) & 0x7FFFFFFF
                total += extended * 1024 * 1024
            elif size and size != 0x7FFF:
                if size & 0x8000:
                    total += (size & 0x7FFF) * 1024
                else:
                    total += size * 1024 * 1024
        end = offset + length
        while end + 1 < len(data) and data[end : end + 2] != b"\x00\x00":
            end += 1
        offset = end + 2 if end + 1 < len(data) else len(data)
    return total


def read_dmi_memory_bytes() -> int:
    try:
        data = Path("/sys/firmware/dmi/tables/DMI").read_bytes()
        total = parse_dmi_table_memory(data)
        if total:
            return total
    except OSError:
        pass
    rc, out, _ = run(["dmidecode", "-t", "17"], timeout=10.0)
    if rc == 0:
        return sum(
            int(size) * (2**30 if unit == "GB" else 2**20)
            for size, unit in re.findall(r"^\s*Size: (\d+) (MB|GB)$", out, re.MULTILINE)
        )
    return 0


def check_limits_resources() -> tuple[str, str]:
    status = STATUS_OK
    problems = []
    details = []

    swap_total = meminfo_bytes("SwapTotal")
    if swap_total is None:
        problems.append("SwapTotal unreadable")
        status = worse_status(status, STATUS_WARN)
    elif swap_total == 0:
        problems.append("no active swap")
        status = worse_status(status, STATUS_WARN)
    else:
        swap_free = meminfo_bytes("SwapFree")
        if swap_free is not None:
            details.append(
                f"swap {swap_total / 2**30:.1f} GiB ({swap_free / 2**30:.1f} GiB free)"
            )
        else:
            details.append(f"swap {swap_total / 2**30:.1f} GiB")

    ac_states = []
    for pattern in (
        "/sys/class/power_supply/AC*/online",
        "/sys/class/power_supply/ACAD/online",
        "/sys/class/power_supply/ADP*/online",
    ):
        for item in glob.glob(pattern):
            value = read_int_file(Path(item))
            if value is not None:
                ac_states.append(value)
    on_ac = any(value == 1 for value in ac_states) if ac_states else True
    if ac_states:
        details.append("power source AC" if on_ac else "power source battery")

    profile = None
    rc, out, err = run(["powerprofilesctl", "get"], timeout=5.0)
    if rc == 0:
        profile = first_line(out) or None
    cpufreq = Path("/sys/devices/system/cpu/cpu0/cpufreq")
    governor_path = cpufreq / "scaling_governor"
    governor = None
    try:
        governor = read_text(governor_path).strip() or None
    except OSError:
        governor = None
    scaling_driver = None
    try:
        scaling_driver = read_text(cpufreq / "scaling_driver").strip() or None
    except OSError:
        scaling_driver = None
    epp = None
    try:
        epp = read_text(cpufreq / "energy_performance_preference").strip() or None
    except OSError:
        epp = None
    if profile:
        details.append(f"power profile {profile}")
    if governor:
        details.append(f"governor {governor}")
    if scaling_driver:
        details.append(f"driver {scaling_driver}")
    if epp:
        details.append(f"energy_performance_preference {epp}")

    if on_ac:
        if profile is None:
            problems.append(
                f"power profile unavailable on AC: {summarize(err or out or 'powerprofilesctl failed')}"
            )
            status = worse_status(status, STATUS_WARN)
        elif profile != "performance":
            problems.append(f"power profile {profile} on AC (expected performance)")
            status = worse_status(status, STATUS_WARN)
        cpu_performance = governor == "performance" or (
            scaling_driver == "intel_pstate" and epp == "performance"
        )
        if governor is not None and not cpu_performance:
            problems.append(f"CPU governor {governor} on AC (expected performance)")
            status = worse_status(status, STATUS_WARN)

    mem_total = meminfo_bytes("MemTotal")
    installed = read_dmi_memory_bytes()
    if mem_total and installed:
        details.append(
            f"RAM {mem_total / 2**30:.1f} of {installed / 2**30:.1f} GiB usable"
        )
        if mem_total < installed * 0.75:
            problems.append(
                f"RAM {mem_total / 2**30:.1f} of {installed / 2**30:.1f} GiB usable (<75%)"
            )
            status = worse_status(status, STATUS_WARN)

    if problems:
        return status, "; ".join(problems + details)
    return STATUS_OK, "; ".join(details)


def parse_nu_ulimit_soft(text: str) -> int | None:
    clean = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
    stripped = clean.strip()
    if not stripped:
        return None
    if "\n" not in stripped and len(stripped.split()) <= 2:
        plain = parse_limit_value(stripped)
        if plain is not None:
            return plain
    fallback = None
    for line in clean.splitlines():
        cells = [cell.strip() for cell in re.split(r"[│|]", line) if cell.strip()]
        if len(cells) < 3:
            continue
        trailing = []
        for cell in reversed(cells):
            value = parse_limit_value(cell)
            if value is None:
                break
            trailing.append(value)
        if len(trailing) >= 2:
            soft = trailing[-1]
            lowered = line.lower()
            if any(key in lowered for key in ("open file", "descriptor", "ulimit")):
                return soft
            if fallback is None:
                fallback = soft
    return fallback


def check_limits_nushell_nofile() -> tuple[str, str]:
    config = HOME / ".config" / "nushell" / "config.nu"
    attempts = [["nu", "-c", "ulimit -n"]]
    if config.exists():
        attempts.append(["nu", "--config", str(config), "-c", "ulimit -n"])
    last_error = ""
    for cmd in attempts:
        rc, out, err = run(cmd, timeout=10.0)
        if rc == 0:
            soft = parse_nu_ulimit_soft(out)
            if soft is not None:
                shown = "infinity" if soft == sys.maxsize else str(soft)
                if soft == sys.maxsize or soft >= 65536:
                    return STATUS_OK, f"nu soft RLIMIT_NOFILE={shown}"
                return STATUS_FAIL, f"nu soft RLIMIT_NOFILE={shown} (<65536)"
            last_error = f"cannot parse nu output: {summarize(out)}"
        else:
            last_error = (
                f"{' '.join(cmd)} failed (exit {rc}): {summarize(err or out)}"
            )
    if shutil.which("nu") is None:
        return STATUS_WARN, "nu not found on PATH"
    return STATUS_WARN, f"cannot determine nu ulimit -n: {last_error}"


def check_sandbox_kvm() -> tuple[str, str]:
    path = Path("/dev/kvm")
    try:
        info = path.stat()
    except FileNotFoundError:
        return STATUS_FAIL, "/dev/kvm missing"
    except OSError as exc:
        return STATUS_FAIL, f"cannot stat /dev/kvm: {exc}"
    if not os.access(path, os.R_OK | os.W_OK):
        return (
            STATUS_FAIL,
            f"/dev/kvm mode {info.st_mode & 0o777:o} uid={info.st_uid} gid={info.st_gid}; no read/write access",
        )
    return STATUS_OK, "/dev/kvm readable and writable"


def browser_e2e_binary() -> Path | None:
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return find_chrome_binary()


def check_screen_browser_e2e() -> tuple[str, str]:
    status = STATUS_OK
    problems = []
    details = []

    chrome = browser_e2e_binary()
    if chrome is None:
        status = worse_status(status, STATUS_FAIL)
        problems.append("no Chromium binary found")
    else:
        url = "data:text/html,<script>document.title='ok-'+(1+1)</script>"
        with tempfile.TemporaryDirectory(prefix="manara-doctor-chrome-") as profile:
            cmd = [
                str(chrome),
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-networking",
                f"--user-data-dir={profile}",
                "--dump-dom",
                url,
            ]
            rc, out, err = run(cmd, timeout=30.0)
        if rc != 0:
            status = worse_status(status, STATUS_FAIL)
            problems.append(
                f"{chrome.name} headless dump-dom failed (exit {rc}): {summarize(err or out)}"
            )
        elif "ok-2" not in out:
            status = worse_status(status, STATUS_FAIL)
            problems.append(
                f"{chrome.name} headless dump-dom missing ok-2: {summarize(out)}"
            )
        else:
            details.append(f"{chrome.name} headless ok-2")

    addresses, error = listeners_on_port(9222)
    if addresses is None:
        status = worse_status(status, STATUS_WARN)
        problems.append(f"cannot check port 9222: {error}")
    elif addresses:
        status = worse_status(status, STATUS_WARN)
        problems.append(
            f"CDP port 9222 listening on {', '.join(sorted(set(addresses)))}"
        )
    else:
        details.append("port 9222 closed")

    return status, "; ".join(problems + details)


def check_jobs_orphans() -> tuple[str, str]:
    rc, out, err = run(["ss", "-tlnpH"], timeout=10.0)
    if rc != 0:
        return STATUS_WARN, f"ss failed: {summarize(err or out or f'exit {rc}')}"
    strays = []
    for line in out.splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        local = fields[3]
        _, sep, port_text = local.rpartition(":")
        if not sep or not port_text.isdigit():
            continue
        port = int(port_text)
        if port < 1024 or port in KNOWN_DEV_PORTS:
            continue
        for name, _ in re.findall(r'\("([^"]+)",pid=(\d+)', line):
            base = name.strip().lower()
            if DEV_PROCESS_RE.match(base):
                strays.append(f"{name}:{port}")
    if strays:
        unique = sorted(set(strays))
        return STATUS_WARN, "stray dev server listeners: " + ", ".join(unique)
    return STATUS_OK, "no stray dev server listeners"


def check_time_sync() -> tuple[str, str]:
    rc, out, err = run(["chronyc", "tracking"], timeout=5.0)
    if rc == 0 and out.strip():
        leap_match = re.search(r"^Leap status\s*:\s*(.+)$", out, re.MULTILINE)
        offset_match = re.search(
            r"^System time\s*:\s*([+-]?[0-9.eE]+)\s+seconds", out, re.MULTILINE
        )
        if leap_match and offset_match:
            leap = leap_match.group(1).strip()
            try:
                offset = abs(float(offset_match.group(1)))
            except ValueError:
                offset = None
            if offset is not None:
                if leap.lower() != "normal":
                    return (
                        STATUS_FAIL,
                        f"chrony not synchronized (leap status {leap}, offset {offset:.3f}s)",
                    )
                if offset > 2.0:
                    return STATUS_FAIL, f"chrony offset {offset:.3f}s (>2.0s)"
                return STATUS_OK, f"chrony synchronized, offset {offset:.3f}s"

    rc, out, err = run(["timedatectl", "show"], timeout=5.0)
    if rc != 0:
        return (
            STATUS_WARN,
            f"chronyc and timedatectl failed: {summarize(err or out)}",
        )
    props: dict[str, str] = {}
    for line in out.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            props[key.strip()] = value.strip()
    sync = props.get("NTPSynchronized", "").lower()
    if sync not in ("yes", "no"):
        return STATUS_WARN, f"cannot read NTPSynchronized: {summarize(out)}"
    if sync == "no":
        return STATUS_FAIL, "NTP not synchronized (timedatectl NTPSynchronized=no)"
    offset_text = props.get("SystemClockOffset")
    if offset_text:
        match = re.match(r"([+-]?[0-9.]+)", offset_text)
        if match:
            offset = abs(float(match.group(1)))
            if offset > 2.0:
                return STATUS_FAIL, f"clock offset {offset:.3f}s (>2.0s)"
            return STATUS_OK, f"NTP synchronized, offset {offset:.3f}s (timedatectl)"
    return STATUS_OK, "NTP synchronized (timedatectl; offset not reported)"


def check_tailscale_expiry() -> tuple[str, str]:
    rc, out, err = run(["tailscale", "status", "--json", "--peers=false"], timeout=10.0)
    if rc != 0:
        return (
            STATUS_FAIL,
            f"tailscale status failed (exit {rc}): {summarize(err or out)}",
        )
    try:
        status = json.loads(out)
    except json.JSONDecodeError as exc:
        return STATUS_FAIL, f"tailscale status returned invalid JSON: {exc}"
    if not isinstance(status, dict):
        return STATUS_FAIL, "tailscale status JSON is not an object"
    me = status.get("Self")
    if not isinstance(me, dict):
        return STATUS_WARN, "tailscale status has no Self section"
    if me.get("KeyExpiryDisabled"):
        return STATUS_OK, "Tailscale node key expiry disabled"
    expiry = me.get("KeyExpiry")
    if not expiry or not isinstance(expiry, str):
        return STATUS_OK, "Tailscale node key has no expiry"
    try:
        expiry_dt = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
        if expiry_dt.tzinfo is None:
            expiry_dt = expiry_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return STATUS_WARN, f"cannot parse Tailscale KeyExpiry: {expiry}"
    now = datetime.now(timezone.utc)
    left = expiry_dt - now
    total_days = left.total_seconds() / 86400
    if left.total_seconds() <= 0:
        return (
            STATUS_FAIL,
            f"Tailscale node key expired {expiry_dt.date().isoformat()} ({abs(total_days):.1f} days ago)",
        )
    if left <= timedelta(days=14):
        return (
            STATUS_WARN,
            f"Tailscale node key expires {expiry_dt.date().isoformat()} in {total_days:.1f} days",
        )
    return (
        STATUS_OK,
        f"Tailscale node key expires {expiry_dt.date().isoformat()} in {total_days:.0f} days",
    )


CHECKS = [
    ("shell.t3-path", check_shell_t3_path),
    ("shell.tools", check_shell_tools),
    ("services.core", check_services_core),
    ("sleep.disabled", check_sleep_disabled),
    ("watchdog.kernel", check_watchdog_kernel),
    ("limits.system", check_limits_system),
    ("sandbox.bwrap", check_sandbox_bwrap),
    ("sandbox.nix-ld", check_sandbox_nix_ld),
    ("screen.vnc", check_screen_vnc),
    ("screen.spaces", check_screen_spaces),
    ("screen.desktop-mcp", check_screen_desktop_mcp),
    ("storage.mounts", check_storage_mounts),
    ("firewall.tailscale", check_firewall_tailscale),
    ("manifest.agents", check_manifest_agents),
    ("kernel.health", check_kernel_health),
    ("jobs.oom", check_jobs_oom),
    ("storage.usage", check_storage_usage),
    ("limits.resources", check_limits_resources),
    ("limits.nushell-nofile", check_limits_nushell_nofile),
    ("sandbox.kvm", check_sandbox_kvm),
    ("screen.browser-e2e", check_screen_browser_e2e),
    ("jobs.orphans", check_jobs_orphans),
    ("time.sync", check_time_sync),
    ("tailscale.expiry", check_tailscale_expiry),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only diagnostics for the Manara agent host.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    results = []
    for name, check in CHECKS:
        try:
            status, detail = normalize_result(check())
        except Exception as exc:  # keep one broken probe from hiding the rest
            status = STATUS_FAIL
            detail = f"error: {type(exc).__name__}: {exc}"
        detail = summarize(str(detail), 500)
        results.append(
            {
                "name": name,
                "status": status,
                "ok": status != STATUS_FAIL,
                "detail": detail,
            }
        )

    failed = [result for result in results if result["status"] == STATUS_FAIL]
    warned = [result for result in results if result["status"] == STATUS_WARN]
    passed = len(results) - len(failed) - len(warned)

    if args.json:
        print(
            json.dumps(
                {
                    "ok": not failed,
                    "summary": {"ok": passed, "warn": len(warned), "fail": len(failed)},
                    "checks": results,
                },
                indent=2,
            )
        )
    else:
        name_width = max(len("CHECK"), *(len(result["name"]) for result in results))
        status_width = len("STATUS")
        print(f"{'CHECK':<{name_width}}  {'STATUS':<{status_width}}  DETAIL")
        for result in results:
            print(
                f"{result['name']:<{name_width}}  {result['status']:<{status_width}}  {result['detail']}"
            )
        print(f"\n{passed} ok, {len(warned)} warn, {len(failed)} fail")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
