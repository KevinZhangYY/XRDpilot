"""User-specific login boundaries. Never contact a service or read real credentials."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from xrdpilot import codex_cli, providers, workflow


class CodexLoginTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.profile = self.tmp / "user-a" / "codex"
        self.enterContext(patch.object(codex_cli, "profile", return_value=self.profile))

    def test_logged_out_refuses_before_copy_or_engine(self):
        out = self.tmp / "not-started"
        with patch.object(codex_cli, "executable", return_value="codex"), patch(
            "xrdpilot.core.execute"
        ) as execute, patch.object(providers, "codex") as planner:
            with self.assertRaisesRegex(RuntimeError, "请先"):
                workflow.refine(
                    out,
                    Path("examples/demo.xy"),
                    [Path("examples/demo.cif")],
                    ["gsas2"],
                    1.5406,
                    12,
                    agent_settings={"provider": {"kind": "codex"}},
                )
            self.assertFalse(out.exists())
            execute.assert_not_called()
            planner.assert_not_called()

    def test_missing_cli_never_falls_back_to_the_desktop_app(self):
        with patch("shutil.which", return_value=None), self.assertRaisesRegex(
            RuntimeError, "未找到 Codex CLI"
        ):
            codex_cli.logged_in()

    def test_switch_accounts_keeps_uploads_and_resets_consent(self):
        from streamlit.testing.v1 import AppTest

        ready = self.enterContext(
            patch.object(codex_cli, "logged_in", return_value=False)
        )

        def authorize(*, interactive):
            self.assertFalse(interactive)
            ready.return_value = True
            return 0

        self.enterContext(patch.object(codex_cli, "login", side_effect=authorize))
        self.enterContext(
            patch.object(
                codex_cli,
                "logout",
                side_effect=lambda: setattr(ready, "return_value", False),
            )
        )
        app = AppTest.from_file(
            str(Path(codex_cli.__file__).with_name("ui.py")), default_timeout=45
        ).run()
        for key, name in (("scan", "demo.xy"), ("initial", "demo.cif")):
            app.file_uploader(key=key).upload(
                name, (Path("examples") / name).read_bytes()
            ).run()
        app.button(key="codex_login").click().run()
        app.checkbox(key="send_codex").check().run()
        app.button(key="codex_logout").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.button[-1].disabled)
        app.button(key="codex_login").click().run()
        self.assertFalse(app.checkbox(key="send_codex").value)
        self.assertTrue(app.file_uploader(key="scan").value)
        self.assertTrue(app.file_uploader(key="initial").value)

    @unittest.skipIf(os.name == "nt", "POSIX executable fixture")
    def test_separate_profiles_exec_and_logout(self):
        # A stand-in executable behaves like a CLI with its own opaque session.
        cli = self.tmp / "codex"
        cli.write_text(
            """#!/usr/bin/env python3
import os, sys
from pathlib import Path
for key in ('OPENAI_API_KEY','CODEX_API_KEY','XRDPILOT_API_KEY','OPENAI_BASE_URL','CODEX_ACCESS_TOKEN'):
    assert key not in os.environ
store = Path(os.environ['CODEX_HOME'])
assert store.parent.name in ('user-a', 'user-b')
session = store / 'test-session'
args = sys.argv[1:]
assert args[:4] == ['-c','cli_auth_credentials_store="file"','-c','forced_login_method="chatgpt"']
args = args[4:]
if args == ['login', 'status']:
    sys.exit(0 if session.is_file() else 1)
elif args in (['login'],['login', '--device-auth']):
    session.touch()
elif args == ['logout']:
    session.unlink()
elif args[0] == 'exec':
    assert session.exists() and '--ignore-user-config' in args and '--ephemeral' in args
    assert sys.stdin.read() == 'summary'
    Path(args[args.index('-o')+1]).write_text(store.parent.name)
else:
    sys.exit(2)
"""
        )
        cli.chmod(0o700)
        with patch.object(codex_cli, "executable", return_value=str(cli)), patch.dict(
            os.environ,
            OPENAI_API_KEY="test",
            CODEX_API_KEY="test",
            XRDPILOT_API_KEY="test",
            OPENAI_BASE_URL="https://example.org",
            CODEX_ACCESS_TOKEN="test",
        ):
            self.assertEqual(codex_cli.login(), 0)
            self.assertEqual(providers.codex("summary", {}, ""), "user-a")
            other = self.tmp / "user-b" / "codex"
            with patch.object(codex_cli, "profile", return_value=other):
                with self.assertRaisesRegex(RuntimeError, "请先"):
                    providers.codex("summary", {}, "")
                self.assertEqual(codex_cli.login(device=True), 0)
                self.assertEqual(providers.codex("summary", {}, ""), "user-b")
                codex_cli.logout()
                self.assertFalse(codex_cli.logged_in())
            self.assertTrue(codex_cli.logged_in())
            self.assertEqual(self.profile.stat().st_mode & 0o777, 0o700)
