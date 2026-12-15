#!/usr/bin/env python3
"""Cross-platform CLI orchestrator for ros2-devbox (ROS 2 Jazzy)."""

from __future__ import annotations

import argparse
import os
import platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
COMPOSE_FILE = PROJECT_ROOT / "docker-compose.yml"
STATE_DIR = PROJECT_ROOT / ".devbox"
OVERRIDE_FILE = STATE_DIR / "compose.override.yml"
SERVICE_NAME = "ros2"
CONTAINER_NAME = "ros2-devbox"
TMUX_SESSION = "ros2-devbox"
WORKSPACE_DIR = "/home/dev/colcon_ws"
DEFAULT_IMAGE = "ghcr.io/leoam24/ros2-devbox:jazzy"


def detect_host_os() -> str:
    """Detect the host environment: 'macos', 'wsl2', 'windows', or 'linux'."""
    system = platform.system()
    if system == "Darwin":
        return "macos"
    if system == "Windows":
        return "windows"
    if system == "Linux":
        release = platform.release().lower()
        if "microsoft" in release or "wsl" in release or os.environ.get("WSL_DISTRO_NAME"):
            return "wsl2"
        proc_version = Path("/proc/version")
        if proc_version.exists():
            try:
                content = proc_version.read_text(encoding="utf-8", errors="ignore").lower()
                if "microsoft" in content or "wsl" in content:
                    return "wsl2"
            except OSError:
                pass
        return "linux"
    return system.lower()


def get_host_ids() -> tuple[int, int]:
    """Return host UID and GID (defaulting to 1000:1000 on Windows)."""
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    gid = os.getgid() if hasattr(os, "getgid") else 1000
    return uid, gid


def resolve_compose_command() -> list[str]:
    """Find 'docker compose' (v2) or fall back to 'docker-compose' (v1)."""
    docker_bin = shutil.which("docker")
    if docker_bin:
        probe = subprocess.run(
            [docker_bin, "compose", "version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if probe.returncode == 0:
            return [docker_bin, "compose"]

    legacy_bin = shutil.which("docker-compose")
    if legacy_bin:
        return [legacy_bin]

    if docker_bin:
        return [docker_bin, "compose"]

    print("Error: Neither 'docker' nor 'docker-compose' was found in PATH.", file=sys.stderr)
    sys.exit(1)


def prepare_linux_gui() -> dict[str, str]:
    """Configure X11 permissions on Linux hosts and return extra env vars."""
    display = os.environ.get("DISPLAY", ":0")
    xhost = shutil.which("xhost")
    if xhost and display:
        res = subprocess.run(
            [xhost, "+local:docker"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            print(
                f"Warning: 'xhost +local:docker' failed ({res.stderr.strip()}). "
                "GUI apps may not open if no X server is active.",
                file=sys.stderr,
            )
    return {"DISPLAY": display}


def prepare_macos_gui() -> dict[str, str]:
    """Start XQuartz if installed and allow localhost X11 connections on macOS."""
    xquartz_candidates = [
        Path("/Applications/Utilities/XQuartz.app"),
        Path("/Applications/XQuartz.app"),
    ]
    xquartz_app = next((p for p in xquartz_candidates if p.exists()), None)
    if not xquartz_app:
        print(
            "Warning: XQuartz not found (checked /Applications/Utilities/XQuartz.app and "
            "/Applications/XQuartz.app). Install XQuartz (brew install --cask xquartz) "
            "for Gazebo/RViz2 GUI support.",
            file=sys.stderr,
        )
    else:
        subprocess.run(
            ["open", "-a", "XQuartz"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        nolisten = subprocess.run(
            ["defaults", "read", "org.xquartz.X11", "nolisten_tcp"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        if nolisten.returncode == 0 and nolisten.stdout.strip() != "0":
            print(
                "Note: Enable 'Allow connections from network clients' in XQuartz Settings -> Security "
                "(or run: defaults write org.xquartz.X11 nolisten_tcp -bool false && restart XQuartz).",
                file=sys.stderr,
            )

    xhost_candidates = [shutil.which("xhost"), "/opt/X11/bin/xhost"]
    xhost = next((p for p in xhost_candidates if p and Path(p).exists()), None)
    if xhost:
        env = os.environ.copy()
        env.setdefault("DISPLAY", ":0")
        for target in ("+localhost", "+127.0.0.1"):
            subprocess.run(
                [xhost, target],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )

    return {
        "DISPLAY": "host.docker.internal:0",
        "LIBGL_ALWAYS_SOFTWARE": "1",
    }


def prepare_wsl2_gui() -> dict[str, str]:
    """Collect WSLg Wayland/X11 environment variables on Windows 11 WSL2."""
    env_vars = {
        "DISPLAY": os.environ.get("DISPLAY", ":0"),
    }
    if Path("/mnt/wslg").exists():
        env_vars["WAYLAND_DISPLAY"] = os.environ.get("WAYLAND_DISPLAY", "wayland-0")
        env_vars["XDG_RUNTIME_DIR"] = os.environ.get("XDG_RUNTIME_DIR", "/mnt/wslg/runtime-dir")
        env_vars["PULSE_SERVER"] = os.environ.get("PULSE_SERVER", "/mnt/wslg/PulseServer")
    else:
        print(
            "Warning: /mnt/wslg not found. Ensure Windows 11 WSLg is enabled for native GUI support.",
            file=sys.stderr,
        )
    return env_vars


def build_override_config(
    host_os: str,
    enable_gui: bool = True,
    enable_vnc: bool = False,
) -> str:
    """Generate the OS-specific docker-compose override YAML content."""
    env_lines: list[str] = []
    volume_lines: list[str] = []
    device_lines: list[str] = []
    port_lines: list[str] = []
    extra_lines: list[str] = []

    if enable_vnc:
        env_lines.extend(
            [
                '      - "ENABLE_VNC=1"',
                '      - "DISPLAY=:99"',
                '      - "VNC_RESOLUTION=1920x1080x24"',
                '      - "LIBGL_ALWAYS_SOFTWARE=1"',
            ]
        )
        if host_os in {"linux", "wsl2"}:
            extra_lines.append("    network_mode: host")
            env_lines.append('      - "VNC_BIND_ADDR=127.0.0.1"')
        else:
            extra_lines.append("    extra_hosts:")
            extra_lines.append('      - "host.docker.internal:host-gateway"')
            env_lines.append('      - "VNC_BIND_ADDR=0.0.0.0"')
            port_lines.append('      - "7400-7419:7400-7419/udp"')
            port_lines.append('      - "127.0.0.1:6080:6080"')

    elif host_os == "linux":
        extra_lines.append("    network_mode: host")
        if enable_gui:
            gui_env = prepare_linux_gui()
            for k, v in gui_env.items():
                env_lines.append(f'      - "{k}={v}"')
            if Path("/tmp/.X11-unix").exists():
                volume_lines.append("      - /tmp/.X11-unix:/tmp/.X11-unix:rw")
            if Path("/dev/dri").exists():
                device_lines.append("      - /dev/dri:/dev/dri")

    elif host_os == "macos":
        extra_lines.append("    extra_hosts:")
        extra_lines.append('      - "host.docker.internal:host-gateway"')
        port_lines.append('      - "7400-7419:7400-7419/udp"')
        if enable_gui:
            gui_env = prepare_macos_gui()
            for k, v in gui_env.items():
                env_lines.append(f'      - "{k}={v}"')

    elif host_os == "wsl2":
        extra_lines.append("    network_mode: host")
        if enable_gui:
            gui_env = prepare_wsl2_gui()
            for k, v in gui_env.items():
                env_lines.append(f'      - "{k}={v}"')
            if Path("/mnt/wslg").exists():
                volume_lines.append("      - /mnt/wslg:/mnt/wslg")
            if Path("/tmp/.X11-unix").exists():
                volume_lines.append("      - /tmp/.X11-unix:/tmp/.X11-unix:rw")
            if Path("/mnt/wslg/.X11-unix").exists() and not Path("/tmp/.X11-unix").exists():
                volume_lines.append("      - /mnt/wslg/.X11-unix:/tmp/.X11-unix:rw")
            if Path("/dev/dxg").exists():
                device_lines.append("      - /dev/dxg:/dev/dxg")

    else:
        # Native Windows (Docker Desktop without invoking from inside WSL2)
        extra_lines.append("    extra_hosts:")
        extra_lines.append('      - "host.docker.internal:host-gateway"')
        port_lines.append('      - "7400-7419:7400-7419/udp"')
        if enable_gui:
            env_lines.append('      - "DISPLAY=host.docker.internal:0"')

    lines = [
        "# Auto-generated by devbox.py — do not edit manually",
        "services:",
        f"  {SERVICE_NAME}:",
    ]
    lines.extend(extra_lines)
    if env_lines:
        lines.append("    environment:")
        lines.extend(env_lines)
    if volume_lines:
        lines.append("    volumes:")
        lines.extend(volume_lines)
    if device_lines:
        lines.append("    devices:")
        lines.extend(device_lines)
    if port_lines:
        lines.append("    ports:")
        lines.extend(port_lines)

    return "\n".join(lines) + "\n"


def write_override_file(
    host_os: str,
    enable_gui: bool = True,
    enable_vnc: bool = False,
) -> Path:
    """Write the generated compose override file under .devbox/."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    content = build_override_config(
        host_os=host_os,
        enable_gui=enable_gui,
        enable_vnc=enable_vnc,
    )
    OVERRIDE_FILE.write_text(content, encoding="utf-8")
    return OVERRIDE_FILE


def compose_env() -> dict[str, str]:
    """Return environment dictionary with host UID/GID populated for Compose."""
    uid, gid = get_host_ids()
    env = os.environ.copy()
    env["USER_UID"] = str(uid)
    env["USER_GID"] = str(gid)
    env["HOST_UID"] = str(uid)
    env["HOST_GID"] = str(gid)
    return env


def compose_base_cmd(override_path: Path | None = None) -> list[str]:
    """Build the base docker compose command pointing at project root."""
    cmd = resolve_compose_command() + ["-f", str(COMPOSE_FILE)]
    if override_path and override_path.exists():
        cmd.extend(["-f", str(override_path)])
    return cmd


def is_container_running() -> bool:
    """Check whether the ros2-devbox container is currently running."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return False
    res = subprocess.run(
        [docker_bin, "inspect", "-f", "{{.State.Running}}", CONTAINER_NAME],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    return res.returncode == 0 and res.stdout.strip().lower() == "true"


def ensure_docker_daemon(host_os: str) -> bool:
    """Verify that the Docker daemon is reachable and print an OS-specific hint if not."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        print("Error: 'docker' CLI not found in PATH.", file=sys.stderr)
        return False
    probe = subprocess.run(
        [docker_bin, "info"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if probe.returncode == 0:
        return True

    hints = {
        "macos": "Start Docker Desktop (e.g. 'open -a Docker'), OrbStack, or Colima first.",
        "linux": "Start the Docker service (e.g. 'sudo systemctl start docker').",
        "wsl2": "Start Docker Desktop on Windows and enable WSL2 integration.",
        "windows": "Start Docker Desktop first.",
    }
    hint = hints.get(host_os, "Ensure the Docker daemon is running.")
    print(f"Error: Cannot connect to the Docker daemon. {hint}", file=sys.stderr)
    return False


def ensure_running(enable_gui: bool = True, enable_vnc: bool = False) -> bool:
    """Start the container if it is not already running; return True when ready."""
    if is_container_running():
        return True
    print("Container is not running. Starting ros2-devbox...")
    return cmd_up(build=False, enable_gui=enable_gui, enable_vnc=enable_vnc) == 0


def run_checked(cmd: list[str], env: dict[str, str] | None = None) -> int:
    """Run a command with project root as cwd, returning its exit code."""
    proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT), env=env, check=False)
    return proc.returncode


def target_image() -> str:
    """Return the configured Docker image tag."""
    return os.environ.get("DEVBOX_IMAGE", DEFAULT_IMAGE)


def has_local_image(image: str) -> bool:
    """Return True if the Docker image already exists locally."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return False
    res = subprocess.run(
        [docker_bin, "image", "inspect", image],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return res.returncode == 0


def try_pull_image(image: str) -> bool:
    """Attempt to pull the pre-built multi-arch image from registry."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return False
    res = subprocess.run([docker_bin, "pull", image], check=False)
    return res.returncode == 0


def cmd_up(
    build: bool = False,
    enable_gui: bool = True,
    pull: bool = False,
    enable_vnc: bool = False,
) -> int:
    """Pull/build (if needed) and start the devbox container in the background."""
    host_os = detect_host_os()
    if not ensure_docker_daemon(host_os):
        return 1
    (PROJECT_ROOT / "src").mkdir(parents=True, exist_ok=True)
    override_path = write_override_file(
        host_os=host_os,
        enable_gui=enable_gui,
        enable_vnc=enable_vnc,
    )
    gui_mode = "vnc" if enable_vnc else ("on" if enable_gui else "off")
    print(f"[devbox] Detected host OS: {host_os} (GUI={gui_mode})")

    image = target_image()
    if pull:
        print(f"[devbox] Pulling multi-arch image {image}...")
        if not try_pull_image(image) and not has_local_image(image):
            print("[devbox] Pull failed; falling back to local build (--build)...")
            build = True
    elif not build and not has_local_image(image):
        print(f"[devbox] Local image not found. Pulling {image}...")
        if not try_pull_image(image):
            print("[devbox] Pre-built image unavailable; falling back to local build (--build)...")
            build = True

    cmd = compose_base_cmd(override_path) + ["up", "-d"]
    if build:
        cmd.append("--build")
    rc = run_checked(cmd, env=compose_env())
    if rc == 0 and enable_vnc:
        print("[devbox] noVNC desktop ready: http://localhost:6080/vnc.html?autoconnect=1&resize=remote")
    return rc


def cmd_shell(
    no_tmux: bool = False,
    enable_gui: bool = True,
    enable_vnc: bool = False,
) -> int:
    """Open an interactive tmux workspace (or plain bash) inside the container."""
    if not ensure_running(enable_gui=enable_gui, enable_vnc=enable_vnc):
        return 1
    override_path = OVERRIDE_FILE if OVERRIDE_FILE.exists() else None

    if no_tmux:
        inner = f"cd {WORKSPACE_DIR} && exec bash -i"
    else:
        # 3-pane layout: Build | Simulation Gazebo (top-right) | Nodes ROS 2 (bottom-right)
        inner = (
            f"cd {WORKSPACE_DIR} && "
            f"if tmux has-session -t {TMUX_SESSION} 2>/dev/null; then "
            f"exec tmux attach-session -t {TMUX_SESSION}; "
            f"else "
            f"tmux new-session -d -s {TMUX_SESSION} -c {WORKSPACE_DIR} -n dev && "
            f"tmux select-pane -t {TMUX_SESSION}:1.1 -T 'Build' && "
            f"tmux split-window -h -t {TMUX_SESSION}:1.1 -c {WORKSPACE_DIR} && "
            f"tmux select-pane -t {TMUX_SESSION}:1.2 -T 'Simulation Gazebo' && "
            f"tmux split-window -v -t {TMUX_SESSION}:1.2 -c {WORKSPACE_DIR} && "
            f"tmux select-pane -t {TMUX_SESSION}:1.3 -T 'Nodes ROS 2' && "
            f"tmux select-pane -t {TMUX_SESSION}:1.1 && "
            f"exec tmux attach-session -t {TMUX_SESSION}; "
            f"fi"
        )

    cmd = compose_base_cmd(override_path) + [
        "exec",
        "-it",
        "--user",
        "dev",
        SERVICE_NAME,
        "bash",
        "-lc",
        inner,
    ]
    return run_checked(cmd, env=compose_env())


def cmd_build(colcon_args: list[str], enable_gui: bool = True) -> int:
    """Run colcon build --symlink-install inside the container."""
    if not ensure_running(enable_gui=enable_gui):
        return 1
    override_path = OVERRIDE_FILE if OVERRIDE_FILE.exists() else None

    quoted_args = " ".join(shlex.quote(arg) for arg in colcon_args)
    build_cmd = (
        f"source /opt/ros/jazzy/setup.bash && "
        f"cd {WORKSPACE_DIR} && "
        f"colcon build --symlink-install"
        + (f" {quoted_args}" if quoted_args else "")
    )

    cmd = compose_base_cmd(override_path) + [
        "exec",
        "-T" if not sys.stdin.isatty() else "-it",
        "--user",
        "dev",
        SERVICE_NAME,
        "bash",
        "-lc",
        build_cmd,
    ]
    return run_checked(cmd, env=compose_env())


def cmd_clean(force: bool = False) -> int:
    """Remove Docker build volumes (build/, install/, log/) while keeping ./src."""
    if not ensure_docker_daemon(detect_host_os()):
        return 1
    if not force:
        answer = input(
            "This will remove Docker volumes for build/, install/, and log/ "
            "(./src will NOT be touched). Continue? [y/N]: "
        )
        if answer.strip().lower() not in {"y", "yes"}:
            print("Cancelled.")
            return 0

    override_path = OVERRIDE_FILE if OVERRIDE_FILE.exists() else None
    cmd = compose_base_cmd(override_path) + ["down", "-v"]
    return run_checked(cmd, env=compose_env())


def cmd_down() -> int:
    """Stop the container cleanly while preserving build cache volumes."""
    if not ensure_docker_daemon(detect_host_os()):
        return 1
    override_path = OVERRIDE_FILE if OVERRIDE_FILE.exists() else None
    cmd = compose_base_cmd(override_path) + ["down"]
    return run_checked(cmd, env=compose_env())


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="devbox",
        description="Portable ROS 2 Jazzy development container orchestrator.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_up = subparsers.add_parser("up", help="Pull/build (if needed) and start the container.")
    p_up.add_argument("--build", action="store_true", help="Force local rebuild of the Docker image.")
    p_up.add_argument("--pull", action="store_true", help="Pull the latest pre-built multi-arch image.")
    p_up_gui = p_up.add_mutually_exclusive_group()
    p_up_gui.add_argument("--no-gui", action="store_true", help="Disable GUI forwarding setup.")
    p_up_gui.add_argument("--vnc", action="store_true", help="Expose GUI via built-in noVNC in browser (port 6080).")

    p_shell = subparsers.add_parser("shell", help="Open an interactive tmux session in the container.")
    p_shell.add_argument("--no-tmux", action="store_true", help="Open a plain bash shell instead of tmux.")
    p_shell_gui = p_shell.add_mutually_exclusive_group()
    p_shell_gui.add_argument("--no-gui", action="store_true", help="Disable GUI forwarding if auto-starting.")
    p_shell_gui.add_argument("--vnc", action="store_true", help="Auto-start with noVNC if container is stopped.")

    p_build = subparsers.add_parser(
        "build",
        help="Run 'colcon build --symlink-install' inside the container.",
    )
    p_build.add_argument(
        "colcon_args",
        nargs=argparse.REMAINDER,
        help="Extra arguments forwarded to colcon build.",
    )

    p_clean = subparsers.add_parser(
        "clean",
        help="Remove build/install/log Docker volumes for a clean rebuild.",
    )
    p_clean.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt.")

    subparsers.add_parser("down", help="Stop the container while keeping build cache volumes.")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for the devbox CLI."""
    parser = build_parser()
    args, unknown = parser.parse_known_args(argv)

    if unknown and args.command != "build":
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")

    if args.command == "up":
        return cmd_up(
            build=args.build,
            enable_gui=not args.no_gui,
            pull=args.pull,
            enable_vnc=args.vnc,
        )
    if args.command == "shell":
        return cmd_shell(
            no_tmux=args.no_tmux,
            enable_gui=not args.no_gui,
            enable_vnc=args.vnc,
        )
    if args.command == "build":
        extra_args = [a for a in (unknown + args.colcon_args) if a != "--"]
        return cmd_build(colcon_args=extra_args)
    if args.command == "clean":
        return cmd_clean(force=args.yes)
    if args.command == "down":
        return cmd_down()
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
