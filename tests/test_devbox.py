"""Unit tests for the devbox CLI orchestrator."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import devbox


class TestDevbox(unittest.TestCase):
    def test_detect_host_os_macos(self) -> None:
        with mock.patch("platform.system", return_value="Darwin"):
            self.assertEqual(devbox.detect_host_os(), "macos")

    def test_detect_host_os_windows(self) -> None:
        with mock.patch("platform.system", return_value="Windows"):
            self.assertEqual(devbox.detect_host_os(), "windows")

    def test_detect_host_os_wsl2_via_release(self) -> None:
        with (
            mock.patch("platform.system", return_value="Linux"),
            mock.patch("platform.release", return_value="5.15.146.1-microsoft-standard-WSL2"),
        ):
            self.assertEqual(devbox.detect_host_os(), "wsl2")

    def test_override_linux_gui(self) -> None:
        with (
            mock.patch.object(devbox, "prepare_linux_gui", return_value={"DISPLAY": ":1"}),
            mock.patch.object(Path, "exists", return_value=True),
        ):
            cfg = devbox.build_override_config("linux", enable_gui=True)
            self.assertIn("network_mode: host", cfg)
            self.assertIn("DISPLAY=:1", cfg)
            self.assertIn("/tmp/.X11-unix:/tmp/.X11-unix:rw", cfg)
            self.assertIn("/dev/dri:/dev/dri", cfg)

    def test_override_macos_gui(self) -> None:
        with mock.patch.object(
            devbox,
            "prepare_macos_gui",
            return_value={"DISPLAY": "host.docker.internal:0", "LIBGL_ALWAYS_SOFTWARE": "1"},
        ):
            cfg = devbox.build_override_config("macos", enable_gui=True)
            self.assertIn("host.docker.internal:host-gateway", cfg)
            self.assertIn("7400-7419:7400-7419/udp", cfg)
            self.assertIn("DISPLAY=host.docker.internal:0", cfg)
            self.assertIn("LIBGL_ALWAYS_SOFTWARE=1", cfg)

    def test_override_wsl2_gui(self) -> None:
        with (
            mock.patch.object(
                devbox,
                "prepare_wsl2_gui",
                return_value={
                    "DISPLAY": ":0",
                    "WAYLAND_DISPLAY": "wayland-0",
                    "XDG_RUNTIME_DIR": "/mnt/wslg/runtime-dir",
                    "PULSE_SERVER": "/mnt/wslg/PulseServer",
                },
            ),
            mock.patch.object(Path, "exists", return_value=True),
        ):
            cfg = devbox.build_override_config("wsl2", enable_gui=True)
            self.assertIn("network_mode: host", cfg)
            self.assertIn("/mnt/wslg:/mnt/wslg", cfg)
            self.assertIn("WAYLAND_DISPLAY=wayland-0", cfg)

    def test_parser_commands(self) -> None:
        with (
            mock.patch.object(devbox, "cmd_up", return_value=0) as m_up,
            mock.patch.object(devbox, "cmd_shell", return_value=0) as m_shell,
            mock.patch.object(devbox, "cmd_build", return_value=0) as m_build,
            mock.patch.object(devbox, "cmd_clean", return_value=0) as m_clean,
            mock.patch.object(devbox, "cmd_down", return_value=0) as m_down,
        ):
            self.assertEqual(devbox.main(["up", "--build"]), 0)
            m_up.assert_called_once_with(build=True, enable_gui=True, pull=False, enable_vnc=False)

            m_up.reset_mock()
            self.assertEqual(devbox.main(["up", "--pull", "--vnc"]), 0)
            m_up.assert_called_once_with(build=False, enable_gui=True, pull=True, enable_vnc=True)

            self.assertEqual(devbox.main(["shell"]), 0)
            m_shell.assert_called_once_with(no_tmux=False, enable_gui=True, enable_vnc=False)

            self.assertEqual(devbox.main(["build", "--packages-select", "my_pkg"]), 0)
            m_build.assert_called_once_with(colcon_args=["--packages-select", "my_pkg"])

            self.assertEqual(devbox.main(["clean", "-y"]), 0)
            m_clean.assert_called_once_with(force=True)

            self.assertEqual(devbox.main(["down"]), 0)
            m_down.assert_called_once()

    def test_shell_aborts_when_up_fails(self) -> None:
        with (
            mock.patch.object(devbox, "is_container_running", return_value=False),
            mock.patch.object(devbox, "cmd_up", return_value=1),
            mock.patch.object(devbox, "run_checked") as m_run,
        ):
            self.assertEqual(devbox.cmd_shell(), 1)
            m_run.assert_not_called()

    def test_up_fails_cleanly_without_daemon(self) -> None:
        with (
            mock.patch.object(devbox, "ensure_docker_daemon", return_value=False),
            mock.patch.object(devbox, "run_checked") as m_run,
        ):
            self.assertEqual(devbox.cmd_up(build=True), 1)
            m_run.assert_not_called()

    def test_up_pulls_when_missing_and_falls_back_to_build(self) -> None:
        with (
            mock.patch.object(devbox, "detect_host_os", return_value="linux"),
            mock.patch.object(devbox, "ensure_docker_daemon", return_value=True),
            mock.patch.object(devbox, "write_override_file", return_value=devbox.OVERRIDE_FILE),
            mock.patch.object(devbox, "has_local_image", return_value=False),
            mock.patch.object(devbox, "try_pull_image", return_value=False) as m_pull,
            mock.patch.object(devbox, "compose_base_cmd", return_value=["docker", "compose"]),
            mock.patch.object(devbox, "run_checked", return_value=0) as m_run,
        ):
            self.assertEqual(devbox.cmd_up(build=False, enable_gui=False), 0)
            m_pull.assert_called_once()
            called_cmd = m_run.call_args.args[0]
            self.assertIn("--build", called_cmd)

    def test_up_skips_build_when_pull_succeeds(self) -> None:
        with (
            mock.patch.object(devbox, "detect_host_os", return_value="linux"),
            mock.patch.object(devbox, "ensure_docker_daemon", return_value=True),
            mock.patch.object(devbox, "write_override_file", return_value=devbox.OVERRIDE_FILE),
            mock.patch.object(devbox, "has_local_image", return_value=False),
            mock.patch.object(devbox, "try_pull_image", return_value=True) as m_pull,
            mock.patch.object(devbox, "compose_base_cmd", return_value=["docker", "compose"]),
            mock.patch.object(devbox, "run_checked", return_value=0) as m_run,
        ):
            self.assertEqual(devbox.cmd_up(build=False, enable_gui=False), 0)
            m_pull.assert_called_once()
            called_cmd = m_run.call_args.args[0]
            self.assertNotIn("--build", called_cmd)

    def test_override_vnc_macos(self) -> None:
        with mock.patch.object(devbox, "prepare_macos_gui") as m_mac_gui:
            cfg = devbox.build_override_config("macos", enable_gui=True, enable_vnc=True)
            m_mac_gui.assert_not_called()
            self.assertIn("ENABLE_VNC=1", cfg)
            self.assertIn("DISPLAY=:99", cfg)
            self.assertIn("127.0.0.1:6080:6080", cfg)
            self.assertIn("VNC_BIND_ADDR=0.0.0.0", cfg)

    def test_override_vnc_linux(self) -> None:
        cfg = devbox.build_override_config("linux", enable_gui=True, enable_vnc=True)
        self.assertIn("network_mode: host", cfg)
        self.assertIn("ENABLE_VNC=1", cfg)
        self.assertIn("VNC_BIND_ADDR=127.0.0.1", cfg)
        self.assertNotIn("ports:", cfg)


if __name__ == "__main__":
    unittest.main()
