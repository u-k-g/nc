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
import time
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
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only diagnostics for the Manara agent host.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    results = []
    for name, check in CHECKS:
        try:
            ok, detail = check()
        except Exception as exc:  # keep one broken probe from hiding the rest
            ok = False
            detail = f"error: {type(exc).__name__}: {exc}"
        ok = bool(ok)
        detail = summarize(str(detail), 500)
        results.append(
            {
                "name": name,
                "status": "PASS" if ok else "FAIL",
                "ok": ok,
                "detail": detail,
            }
        )

    failed = [result for result in results if not result["ok"]]
    passed = len(results) - len(failed)

    if args.json:
        print(
            json.dumps(
                {
                    "ok": not failed,
                    "summary": {"pass": passed, "fail": len(failed)},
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
        print(f"\n{passed} passed, {len(failed)} failed")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
