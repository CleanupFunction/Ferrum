#!/usr/bin/env python3
"""Unit and integration tests for ./install (standalone and desktop-managed switching)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parent.parent
INSTALL_PATH = ROOT / "install"


def load_install_module(name: str = "ferrum_install"):
    loader = importlib.machinery.SourceFileLoader(name, str(INSTALL_PATH))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_until(predicate, timeout: float = 10.0, interval: float = 0.05) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


def kill_pid_if_alive(pid: int | None) -> None:
    if not isinstance(pid, int) or pid <= 0:
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    if not wait_until(lambda: not pid_alive(pid), timeout=3.0):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    if sys.platform.startswith("linux"):
        try:
            stat = (Path("/proc") / str(pid) / "stat").read_text()
            after_name = stat.rsplit(")", 1)[-1].split()
            if after_name and after_name[0] == "Z":
                return False
        except OSError:
            return False
    return True


FAKE_TS_SERVER_CODE = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import http.server
    import json
    import os
    from pathlib import Path
    import signal
    import sys

    state_dir = Path(os.environ["T3CODE_HOME"]) / "userdata"
    state_dir.mkdir(parents=True, exist_ok=True)
    port = int(os.environ["FAKE_PORT"])
    runtime_path = state_dir / "server-runtime.json"

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)

    def stop(*_args):
        runtime_path.unlink(missing_ok=True)
        os._exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    runtime_path.write_text(json.dumps({
        "version": 1,
        "pid": os.getpid(),
        "port": port,
        "host": "127.0.0.1",
        "origin": f"http://127.0.0.1:{port}",
        "ownerId": f"ts-{os.getpid()}",
    }))
    server.serve_forever()
    """
)


FAKE_DESKTOP_CODE = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import json
    import os
    from pathlib import Path
    import signal
    import subprocess
    import sys
    import time

    home = Path(os.environ["T3CODE_HOME"])
    state_dir = home / "userdata"
    state_dir.mkdir(parents=True, exist_ok=True)
    settings_path = state_dir / "desktop-settings.json"
    launches_log = home / "desktop-launches.jsonl"
    ts_script = os.environ["FAKE_TS_SCRIPT"]

    settings = {}
    if settings_path.exists():
        settings = json.loads(settings_path.read_text())
    local_enabled = settings.get("localEnvironmentEnabled", True) is not False

    with launches_log.open("a") as stream:
        stream.write(json.dumps({
            "pid": os.getpid(),
            "argv": sys.argv,
            "localEnvironmentEnabled": local_enabled,
        }) + "\\n")

    backend = None
    if local_enabled:
        backend_env = dict(os.environ)
        backend_env["ELECTRON_RUN_AS_NODE"] = "1"
        backend_env["T3CODE_DESKTOP_SHELL_DISCOVERY_PENDING"] = "1"
        backend = subprocess.Popen([sys.executable, ts_script], env=backend_env)

    def on_term(*_args):
        # Simulate Electron flushing mainWindowBounds during shutdown.
        current = {}
        if settings_path.exists():
            try:
                current = json.loads(settings_path.read_text())
            except Exception:
                current = {}
        current["mainWindowBounds"] = {"x": 10, "y": 20, "width": 1100, "height": 780}
        settings_path.write_text(json.dumps(current, indent=2) + "\\n")
        if backend is not None and backend.poll() is None:
            backend.terminate()
            try:
                backend.wait(timeout=5)
            except subprocess.TimeoutExpired:
                backend.kill()
        sys.exit(0)

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)

    while True:
        time.sleep(0.1)
    """
)


FAKE_RUST_SERVER_CODE = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import http.server
    import json
    import os
    from pathlib import Path
    import signal
    import sys
    from urllib.parse import parse_qs

    if os.environ.get("FAKE_RUST_FAIL") == "1":
        sys.stderr.write("simulated rust startup failure\\n")
        sys.exit(1)

    args = sys.argv[1:]
    base_dir = Path(os.environ["T3CODE_HOME"])
    host = os.environ.get("T3CODE_HOST", "127.0.0.1")
    port = int(os.environ.get("T3CODE_PORT", "3773"))
    for idx, arg in enumerate(args[:-1]):
        if arg == "--base-dir":
            base_dir = Path(args[idx + 1])
        elif arg == "--host":
            host = args[idx + 1]
        elif arg == "--port":
            port = int(args[idx + 1])

    state_dir = base_dir / "userdata"
    state_dir.mkdir(parents=True, exist_ok=True)
    runtime_path = state_dir / "server-runtime.json"
    env_dump = base_dir / "rust-env.json"
    env_dump.write_text(json.dumps({
        "T3CODE_MODE": os.environ.get("T3CODE_MODE"),
        "T3CODE_NO_BROWSER": os.environ.get("T3CODE_NO_BROWSER"),
        "ELECTRON_RUN_AS_NODE": os.environ.get("ELECTRON_RUN_AS_NODE"),
        "T3CODE_DESKTOP_SHELL_DISCOVERY_PENDING": os.environ.get("T3CODE_DESKTOP_SHELL_DISCOVERY_PENDING"),
        "HAS_BOOTSTRAP_CREDENTIAL": bool(os.environ.get("T3CODE_BOOTSTRAP_CREDENTIAL")),
    }))

    bootstrap = os.environ.get("T3CODE_BOOTSTRAP_CREDENTIAL", "")
    issued_token = "owner-bearer-token-123"
    pairing_code = "PAIRCODE1234"

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ferrum-ok")

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode()
            if self.path == "/oauth/token":
                form = parse_qs(raw)
                if bootstrap and form.get("subject_token", [""])[0] == bootstrap:
                    body = json.dumps({"access_token": issued_token}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(401)
                self.end_headers()
                return
            if self.path == "/api/auth/pairing-token":
                if self.headers.get("Authorization") == f"Bearer {issued_token}":
                    payload = json.loads(raw)
                    (base_dir / "pairing-request.json").write_text(json.dumps(payload))
                    body = json.dumps({"id": "pair-1", "credential": pairing_code}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(401)
                self.end_headers()
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer((host, port), Handler)

    def stop(*_args):
        runtime_path.unlink(missing_ok=True)
        os._exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    runtime_path.write_text(json.dumps({
        "version": 1,
        "pid": os.getpid(),
        "port": port,
        "host": host,
        "origin": f"http://127.0.0.1:{port}",
        "ownerId": f"rust-{os.getpid()}",
    }))
    server.serve_forever()
    """
)


class InstallUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_install_module()

    def test_macos_app_bundle_parsing(self) -> None:
        self.assertEqual(
            self.mod.macos_app_bundle(
                "/Applications/T3 Code (Beta).app/Contents/MacOS/T3 Code (Beta)"
            ),
            "/Applications/T3 Code (Beta).app",
        )
        self.assertEqual(
            self.mod.macos_app_bundle(
                "/Applications/T3 Code (Beta).app/Contents/Frameworks/"
                "T3 Code (Beta) Helper.app/Contents/MacOS/T3 Code (Beta) Helper"
            ),
            "/Applications/T3 Code (Beta).app",
        )
        self.assertIsNone(self.mod.macos_app_bundle("/usr/local/bin/t3 serve"))

    def test_desktop_settings_roundtrip_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "desktop-settings.json"
            saved = self.mod.disable_desktop_local_environment(settings_path)
            self.assertEqual(saved, {"existed": False, "hadKey": False, "previousValue": None})
            self.assertEqual(json.loads(settings_path.read_text()), {"localEnvironmentEnabled": False})

            # If nothing else was added, restoring deletes the file we created.
            self.mod.restore_desktop_local_environment(settings_path, saved)
            self.assertFalse(settings_path.exists())

    def test_desktop_settings_preserves_changes_made_while_switched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "desktop-settings.json"
            saved = self.mod.disable_desktop_local_environment(settings_path)
            # Simulate Electron saving mainWindowBounds while Ferrum is active.
            current = json.loads(settings_path.read_text())
            current["mainWindowBounds"] = {"x": 5, "y": 10, "width": 1000, "height": 700}
            settings_path.write_text(json.dumps(current))

            self.mod.restore_desktop_local_environment(settings_path, saved)
            restored = json.loads(settings_path.read_text())
            self.assertNotIn("localEnvironmentEnabled", restored)
            self.assertEqual(restored["mainWindowBounds"]["width"], 1000)

    def test_desktop_settings_roundtrip_existing_keys_and_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            real_path = Path(tmp) / "real-settings.json"
            link_path = Path(tmp) / "desktop-settings.json"
            real_path.write_text(json.dumps({"updateChannel": "nightly", "localEnvironmentEnabled": True}))
            link_path.symlink_to(real_path)

            saved = self.mod.disable_desktop_local_environment(link_path)
            self.assertTrue(link_path.is_symlink())
            self.assertEqual(saved, {"existed": True, "hadKey": True, "previousValue": True})
            self.assertEqual(
                json.loads(real_path.read_text()),
                {"updateChannel": "nightly", "localEnvironmentEnabled": False},
            )

            self.mod.restore_desktop_local_environment(link_path, saved)
            self.assertTrue(link_path.is_symlink())
            self.assertEqual(
                json.loads(real_path.read_text()),
                {"updateChannel": "nightly", "localEnvironmentEnabled": True},
            )

    def test_desktop_settings_refuses_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "desktop-settings.json"
            settings_path.write_text("{not valid json")
            with self.assertRaises(self.mod.SwitchError):
                self.mod.disable_desktop_local_environment(settings_path)
            self.assertEqual(settings_path.read_text(), "{not valid json")

    def test_confirm_desktop_restart(self) -> None:
        # --yes bypasses prompt even on non-TTY stdin
        fake_stdin = io.StringIO("")
        with mock.patch.object(sys, "stdin", fake_stdin):
            self.mod.confirm_desktop_restart("Restart?", assume_yes=True)
            with self.assertRaises(self.mod.SwitchError) as ctx:
                self.mod.confirm_desktop_restart("Restart?", assume_yes=False)
            self.assertIn("--yes", str(ctx.exception))

        tty_stdin = mock.MagicMock()
        tty_stdin.isatty.return_value = True
        with mock.patch.object(sys, "stdin", tty_stdin), mock.patch("builtins.input", return_value="y"):
            self.mod.confirm_desktop_restart("Restart?", assume_yes=False)
        with mock.patch.object(sys, "stdin", tty_stdin), mock.patch("builtins.input", return_value="n"):
            with self.assertRaises(self.mod.SwitchError) as ctx:
                self.mod.confirm_desktop_restart("Restart?", assume_yes=False)
            self.assertIn("cancelled", str(ctx.exception))

    def test_managed_desktop_ancestor_stops_at_interactive_shell(self) -> None:
        processes = {
            300: {"argv": ["node", "apps/server/dist/bin.mjs"], "command": "node apps/server/dist/bin.mjs", "cwd": "/", "environment": {}, "parent": 200},
            200: {"argv": ["-zsh"], "command": "-zsh", "cwd": "/", "environment": {}, "parent": 100},
            100: {"argv": ["/Applications/T3 Code (Beta).app/Contents/MacOS/T3 Code (Beta)"], "command": "/Applications/T3 Code (Beta).app/Contents/MacOS/T3 Code (Beta)", "cwd": "/", "environment": {}, "parent": 1},
        }
        with mock.patch.object(self.mod, "portable_process", side_effect=lambda pid, require_cwd=True: processes.get(pid)):
            self.assertIsNone(self.mod.managed_desktop_ancestor(300))

    def test_macos_find_and_relaunch_desktop_with_spaces(self) -> None:
        app_bundle = "/Applications/T3 Code (Beta).app"
        ps_output = "\n".join(
            [
                f"89838 1 {app_bundle}/Contents/MacOS/T3 Code (Beta)",
                f"89840 89838 {app_bundle}/Contents/Frameworks/T3 Code (Beta) Helper.app/Contents/MacOS/T3 Code (Beta) Helper --type=renderer",
                f"89850 89838 {app_bundle}/Contents/MacOS/T3 Code (Beta) --require cache.cjs apps/server/dist/bin.mjs --bootstrap-fd 3",
                "12345 1 /usr/bin/other-app",
            ]
        )
        desktop_app = {
            "appBundle": app_bundle,
            "command": f"{app_bundle}/Contents/MacOS/T3 Code (Beta)",
        }
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(
            self.mod, "command_output", return_value=ps_output
        ):
            self.assertEqual(self.mod.find_running_desktop_pids(desktop_app), [89838])

        calls: list[list[str]] = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="")

        with tempfile.TemporaryDirectory() as tmp:
            fake_bundle = Path(tmp) / "T3 Code (Beta).app"
            fake_bundle.mkdir()
            with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(
                subprocess, "run", side_effect=fake_run
            ):
                self.mod.relaunch_desktop(
                    {"appBundle": str(fake_bundle)},
                    base_dir=str(Path.home() / ".t3"),
                    app_link="t3code://pair?pairingUrl=http%3A%2F%2F127.0.0.1%3A3773%2Fpair%23token%3DABC",
                )
        self.assertEqual(
            calls,
            [
                [
                    "open",
                    "-a",
                    str(fake_bundle),
                    "t3code://pair?pairingUrl=http%3A%2F%2F127.0.0.1%3A3773%2Fpair%23token%3DABC",
                ]
            ],
        )

    def test_release_asset_name_mapping(self) -> None:
        self.assertEqual(self.mod.release_asset_name("darwin", "arm64"), "t3code-server-darwin-arm64")
        self.assertEqual(self.mod.release_asset_name("darwin", "x86_64"), "t3code-server-darwin-x64")
        self.assertEqual(self.mod.release_asset_name("linux", "x86_64"), "t3code-server-linux-x64")
        self.assertEqual(self.mod.release_asset_name("linux", "aarch64"), "t3code-server-linux-arm64")
        with self.assertRaises(self.mod.SwitchError):
            self.mod.release_asset_name("freebsd", "x86_64")
        with self.assertRaises(self.mod.SwitchError):
            self.mod.release_asset_name("linux", "riscv64")

    def test_parse_and_verify_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "t3code-server-darwin-x64"
            sample.write_bytes(b"ferrum-binary")
            digest = self.mod.sha256_file(sample)
            parsed = self.mod.parse_sha256sums(f"{digest}  t3code-server-darwin-x64\n{'0'*64} *other\n")
            self.assertEqual(parsed["t3code-server-darwin-x64"], digest)
            self.assertEqual(parsed["other"], "0" * 64)
            self.mod.verify_sha256(sample, digest)
            with self.assertRaises(self.mod.SwitchError):
                self.mod.verify_sha256(sample, "0" * 64)

    def test_runtime_roots_works_without_t3code_home(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("T3CODE_HOME", None)
            roots = self.mod.runtime_roots()
            self.assertGreaterEqual(len(roots), 1)


@unittest.skipUnless(sys.platform.startswith("linux"), "subprocess integration tests rely on Linux /proc")
class InstallIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ferrum-install-test-"))
        self.t3_home = self.tmp / "t3-home"
        self.state_parent = self.tmp / "switch-state"
        self.fake_repo = self.tmp / "repo"
        self.fake_repo.mkdir()
        (self.fake_repo / "target" / "release").mkdir(parents=True)

        # Fake TS server path matches is_typescript_server ("apps/server/dist/bin.mjs").
        self.ts_script = self.tmp / "apps" / "server" / "dist" / "bin.mjs"
        self.ts_script.parent.mkdir(parents=True)
        self.ts_script.write_text(FAKE_TS_SERVER_CODE)
        self.ts_script.chmod(0o755)

        # Fake desktop script path matches DESKTOP_MARKERS ("t3-code").
        self.desktop_script = self.tmp / "t3-code-desktop.py"
        self.desktop_script.write_text(FAKE_DESKTOP_CODE)
        self.desktop_script.chmod(0o755)

        # Fake Rust server binary at target/release/t3code-server.
        self.rust_binary = self.fake_repo / "target" / "release" / "t3code-server"
        self.rust_binary.write_text(FAKE_RUST_SERVER_CODE)
        self.rust_binary.chmod(0o755)

        self.port = free_port()
        self.spawned_procs: list[subprocess.Popen[bytes]] = []

    def tearDown(self) -> None:
        # Clean up any remaining fake desktop / server processes.
        state_path = self.state_parent / "ferrum-switch" / "state.json"
        if state_path.exists():
            try:
                state = json.loads(state_path.read_text())
                kill_pid_if_alive(state.get("rustPid"))
                desktop = state.get("desktopApp")
                if isinstance(desktop, dict):
                    kill_pid_if_alive(desktop.get("pid"))
                    kill_pid_if_alive(desktop.get("relaunchedPid"))
            except Exception:
                pass
        runtime_path = self.t3_home / "userdata" / "server-runtime.json"
        if runtime_path.exists():
            try:
                kill_pid_if_alive(json.loads(runtime_path.read_text()).get("pid"))
            except Exception:
                pass
        launches = self.t3_home / "desktop-launches.jsonl"
        if launches.exists():
            for line in launches.read_text().splitlines():
                try:
                    kill_pid_if_alive(json.loads(line).get("pid"))
                except Exception:
                    pass
        for proc in self.spawned_procs:
            if proc.poll() is None:
                kill_pid_if_alive(proc.pid)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def load_isolated_module(self):
        env_patch = {
            "T3CODE_HOME": str(self.t3_home),
            "FERRUM_SWITCH_STATE": str(self.state_parent),
        }
        old_env = {k: os.environ.get(k) for k in env_patch}
        os.environ.update(env_patch)
        try:
            mod = load_install_module(f"ferrum_install_{id(self)}_{time.monotonic_ns()}")
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        mod.ROOT = self.fake_repo
        return mod

    def start_fake_desktop(self) -> subprocess.Popen[bytes]:
        env = dict(os.environ)
        env["T3CODE_HOME"] = str(self.t3_home)
        env["FAKE_PORT"] = str(self.port)
        env["FAKE_TS_SCRIPT"] = str(self.ts_script)
        proc = subprocess.Popen([sys.executable, str(self.desktop_script)], env=env)
        self.spawned_procs.append(proc)
        runtime_path = self.t3_home / "userdata" / "server-runtime.json"
        self.assertTrue(wait_until(lambda: runtime_path.exists()), "fake desktop did not start TS server")
        return proc

    def test_desktop_switch_and_restore_end_to_end(self) -> None:
        settings_path = self.t3_home / "userdata" / "desktop-settings.json"
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps({"updateChannel": "nightly"}) + "\n")

        desktop_proc = self.start_fake_desktop()
        runtime_path = self.t3_home / "userdata" / "server-runtime.json"
        original_ts_pid = json.loads(runtime_path.read_text())["pid"]

        env_vars = {
            "T3CODE_HOME": str(self.t3_home),
            "FERRUM_SWITCH_STATE": str(self.state_parent),
        }
        with mock.patch.dict(os.environ, env_vars):
            mod = self.load_isolated_module()

            # 1. --status identifies the desktop-managed server.
            candidate = mod.discover()
            self.assertIsNotNone(candidate.get("desktopApp"))
            self.assertEqual(candidate["desktopApp"]["pid"], desktop_proc.pid)
            self.assertEqual(candidate["desktopSettingsPath"], str(settings_path))

            # 2. Declining the prompt leaves desktop and settings untouched.
            tty_stdin = mock.MagicMock()
            tty_stdin.isatty.return_value = True
            with mock.patch.object(sys, "stdin", tty_stdin), mock.patch(
                "builtins.input", return_value="n"
            ), mock.patch.object(mod, "build_rust") as mock_build:
                with self.assertRaises(mod.SwitchError):
                    mod.rust_switch(assume_yes=False)
            mock_build.assert_not_called()
            self.assertTrue(pid_alive(desktop_proc.pid))
            self.assertTrue(pid_alive(original_ts_pid))
            self.assertEqual(json.loads(settings_path.read_text()), {"updateChannel": "nightly"})

            # 3. Accepting the prompt switches to Ferrum, disables local env, and relaunches desktop with pairing link.
            with mock.patch.object(sys, "stdin", tty_stdin), mock.patch(
                "builtins.input", return_value="y"
            ), mock.patch.object(mod, "build_rust"):
                mod.rust_switch(assume_yes=False)

            self.assertFalse(pid_alive(desktop_proc.pid))
            self.assertFalse(pid_alive(original_ts_pid))

            # Desktop settings has localEnvironmentEnabled=false AND preserves shutdown mainWindowBounds + updateChannel!
            updated_settings = json.loads(settings_path.read_text())
            self.assertFalse(updated_settings["localEnvironmentEnabled"])
            self.assertEqual(updated_settings["updateChannel"], "nightly")
            self.assertEqual(updated_settings["mainWindowBounds"]["width"], 1100)

            # Ferrum started in web mode without ELECTRON_RUN_AS_NODE and minted a pairing link.
            rust_env = json.loads((self.t3_home / "rust-env.json").read_text())
            self.assertEqual(rust_env["T3CODE_MODE"], "web")
            self.assertEqual(rust_env["T3CODE_NO_BROWSER"], "true")
            self.assertIsNone(rust_env["ELECTRON_RUN_AS_NODE"])
            self.assertIsNone(rust_env["T3CODE_DESKTOP_SHELL_DISCOVERY_PENDING"])
            self.assertTrue(rust_env["HAS_BOOTSTRAP_CREDENTIAL"])

            state = json.loads(mod.STATE_PATH.read_text())
            self.assertTrue(state["desktopManaged"])
            self.assertEqual(state["mode"], "rust")
            rust_pid = state["rustPid"]
            self.assertTrue(pid_alive(rust_pid))

            # Relaunched desktop received the t3code://pair?pairingUrl=... argument and did NOT spawn a TS backend.
            launches_path = self.t3_home / "desktop-launches.jsonl"
            self.assertTrue(
                wait_until(lambda: len(launches_path.read_text().splitlines()) >= 2),
                "desktop was not relaunched after --rust",
            )
            launches = [json.loads(line) for line in launches_path.read_text().splitlines()]
            self.assertTrue(launches[0]["localEnvironmentEnabled"])
            self.assertFalse(launches[1]["localEnvironmentEnabled"])
            relaunched_desktop_pid = launches[1]["pid"]
            self.assertTrue(pid_alive(relaunched_desktop_pid))
            app_links = [arg for arg in launches[1]["argv"] if arg.startswith("t3code://pair?")]
            self.assertEqual(len(app_links), 1)
            pairing_url = parse_qs(urlsplit(app_links[0]).query)["pairingUrl"][0]
            self.assertEqual(pairing_url, f"http://127.0.0.1:{self.port}/pair#token=PAIRCODE1234")

            # 4. --original declined interactively leaves Ferrum and relaunched desktop running.
            with mock.patch.object(sys, "stdin", tty_stdin), mock.patch(
                "builtins.input", return_value="n"
            ):
                with self.assertRaises(mod.SwitchError):
                    mod.restore_original(state, assume_yes=False)
            self.assertTrue(pid_alive(relaunched_desktop_pid))
            self.assertTrue(pid_alive(rust_pid))

            # 5. --original accepted reverses the switch cleanly.
            with mock.patch.object(sys, "stdin", tty_stdin), mock.patch(
                "builtins.input", return_value="yes"
            ):
                mod.restore_original(state, assume_yes=False)

            self.assertFalse(pid_alive(relaunched_desktop_pid))
            self.assertFalse(pid_alive(rust_pid))
            self.assertFalse(mod.STATE_PATH.exists())
            self.assertFalse(mod.DESKTOP_ENV_PATH.exists())

            restored_settings = json.loads(settings_path.read_text())
            self.assertNotIn("localEnvironmentEnabled", restored_settings)
            self.assertEqual(restored_settings["updateChannel"], "nightly")
            self.assertEqual(restored_settings["mainWindowBounds"]["width"], 1100)

            launches = [json.loads(line) for line in launches_path.read_text().splitlines()]
            self.assertEqual(len(launches), 3)
            self.assertTrue(launches[2]["localEnvironmentEnabled"])
            # Relaunched desktop does NOT replay old t3code://pair link.
            self.assertFalse(any(arg.startswith("t3code://") for arg in launches[2]["argv"]))
            restored_runtime = json.loads(runtime_path.read_text())
            self.assertTrue(pid_alive(restored_runtime["pid"]))
            self.assertNotEqual(restored_runtime["pid"], rust_pid)

    def test_desktop_switch_rolls_back_when_rust_fails(self) -> None:
        settings_path = self.t3_home / "userdata" / "desktop-settings.json"
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps({"updateChannel": "latest"}) + "\n")

        self.start_fake_desktop()
        runtime_path = self.t3_home / "userdata" / "server-runtime.json"
        # Replace the fake Rust binary with one that exits immediately.
        self.rust_binary.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(1)\n")
        self.rust_binary.chmod(0o755)

        env_vars = {
            "T3CODE_HOME": str(self.t3_home),
            "FERRUM_SWITCH_STATE": str(self.state_parent),
        }
        with mock.patch.dict(os.environ, env_vars):
            mod = self.load_isolated_module()
            with mock.patch.object(mod, "build_rust"):
                with self.assertRaises(mod.SwitchError):
                    mod.rust_switch(assume_yes=True)

            # Desktop settings restored, switch state cleaned up, and desktop + TS server back up!
            self.assertFalse(mod.STATE_PATH.exists())
            restored_settings = json.loads(settings_path.read_text())
            self.assertNotIn("localEnvironmentEnabled", restored_settings)
            self.assertEqual(restored_settings["updateChannel"], "latest")
            restored_runtime = json.loads(runtime_path.read_text())
            self.assertTrue(pid_alive(restored_runtime["pid"]))
            self.assertTrue(restored_runtime["ownerId"].startswith("ts-"))

    def test_desktop_restore_when_desktop_already_quit_needs_no_prompt(self) -> None:
        self.start_fake_desktop()
        runtime_path = self.t3_home / "userdata" / "server-runtime.json"
        settings_path = self.t3_home / "userdata" / "desktop-settings.json"
        env_vars = {
            "T3CODE_HOME": str(self.t3_home),
            "FERRUM_SWITCH_STATE": str(self.state_parent),
        }
        with mock.patch.dict(os.environ, env_vars):
            mod = self.load_isolated_module()
            with mock.patch.object(mod, "build_rust"):
                mod.rust_switch(assume_yes=True)
            state = json.loads(mod.STATE_PATH.read_text())
            relaunched_pid = state["desktopApp"]["relaunchedPid"]
            kill_pid_if_alive(relaunched_pid)
            self.assertFalse(pid_alive(relaunched_pid))

            # Non-TTY stdin with assume_yes=False succeeds because T3 Code Desktop is not running.
            with mock.patch.object(sys, "stdin", io.StringIO("")):
                mod.restore_original(state, assume_yes=False)
            self.assertFalse(mod.STATE_PATH.exists())
            self.assertFalse(pid_alive(state["rustPid"]))
            self.assertNotIn("localEnvironmentEnabled", json.loads(settings_path.read_text()))
            restored_runtime = json.loads(runtime_path.read_text())
            self.assertTrue(pid_alive(restored_runtime["pid"]))
            self.assertTrue(restored_runtime["ownerId"].startswith("ts-"))

    def test_standalone_switch_and_restore_needs_no_prompt(self) -> None:
        env = dict(os.environ)
        env["T3CODE_HOME"] = str(self.t3_home)
        env["FAKE_PORT"] = str(self.port)
        ts_proc = subprocess.Popen([sys.executable, str(self.ts_script)], env=env)
        self.spawned_procs.append(ts_proc)
        runtime_path = self.t3_home / "userdata" / "server-runtime.json"
        self.assertTrue(wait_until(lambda: runtime_path.exists()), "standalone TS server did not start")

        env_vars = {
            "T3CODE_HOME": str(self.t3_home),
            "FERRUM_SWITCH_STATE": str(self.state_parent),
        }
        with mock.patch.dict(os.environ, env_vars), mock.patch.object(sys, "stdin", io.StringIO("")):
            mod = self.load_isolated_module()
            with mock.patch.object(mod, "build_rust"):
                mod.rust_switch(assume_yes=False)
            state = json.loads(mod.STATE_PATH.read_text())
            self.assertFalse(state["desktopManaged"])
            self.assertTrue(pid_alive(state["rustPid"]))

            mod.restore_original(state, assume_yes=False)
            self.assertFalse(mod.STATE_PATH.exists())
            self.assertFalse(pid_alive(state["rustPid"]))
            restored_runtime = json.loads(runtime_path.read_text())
            self.assertTrue(pid_alive(restored_runtime["pid"]))
            self.assertTrue(restored_runtime["ownerId"].startswith("ts-"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
