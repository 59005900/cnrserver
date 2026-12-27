import contextlib
import io
import sys
import unittest
from unittest.mock import patch

import build_apk


class BuilderSelection(unittest.TestCase):
    def test_default_and_explicit_820_use_same_recipe(self):
        for options in ([], ["--version", "8.2.0"]):
            with self.subTest(options=options), patch.object(build_apk.android_820, "build") as build:
                with patch.object(sys, "argv", ["build_apk.py", "--abi", "x86", *options]):
                    build_apk.main()
                build.assert_called_once()
                self.assertEqual(build.call_args.args[0].abi, ["x86"])

    def test_unsupported_profile_rejected_before_build(self):
        with patch.object(build_apk, "RECIPES", {}), patch.object(sys, "argv", ["build_apk.py"]):
            with self.assertRaises(SystemExit) as failure, contextlib.redirect_stderr(io.StringIO()):
                build_apk.main()
            self.assertEqual(failure.exception.code, 2)

    def test_list_builders(self):
        output = io.StringIO()
        with patch.object(sys, "argv", ["build_apk.py", "--list-versions"]), contextlib.redirect_stdout(output):
            build_apk.main()
        self.assertIn("8.2.0 android-820", output.getvalue())
        self.assertEqual(len(output.getvalue().splitlines()), 1)
