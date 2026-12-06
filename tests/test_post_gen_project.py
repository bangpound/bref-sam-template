import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hooks"))

from post_gen_project import (
    REQUIRED_PACKAGES,
    _is_process_successful,
    main,
    missing_packages,
    run_composer_create_project,
)


class TestIsProcessSuccessful(unittest.TestCase):
    def test_returns_true_on_zero_exit(self):
        proc = MagicMock()
        proc.poll.return_value = 0
        self.assertTrue(_is_process_successful(proc))

    def test_returns_false_on_nonzero_exit(self):
        proc = MagicMock()
        proc.poll.return_value = 1
        self.assertFalse(_is_process_successful(proc))

    def test_returns_false_on_negative_exit(self):
        proc = MagicMock()
        proc.poll.return_value = -1
        self.assertFalse(_is_process_successful(proc))


class TestRunComposerCreateProject(unittest.TestCase):
    def _make_mock_proc(self, exit_code):
        mock_proc = MagicMock()
        mock_proc.poll.return_value = exit_code
        mock_proc.__enter__ = lambda s: s
        mock_proc.__exit__ = MagicMock(return_value=False)
        return mock_proc

    def test_returns_true_on_success(self):
        with patch("post_gen_project.subprocess.Popen", return_value=self._make_mock_proc(0)):
            self.assertTrue(run_composer_create_project())

    def test_returns_false_on_failure(self):
        with patch("post_gen_project.subprocess.Popen", return_value=self._make_mock_proc(1)):
            self.assertFalse(run_composer_create_project())

    def test_invokes_composer_create_project_command(self):
        mock_proc = self._make_mock_proc(0)
        with patch("post_gen_project.subprocess.Popen", return_value=mock_proc) as mock_popen:
            run_composer_create_project()
        args = mock_popen.call_args[0][0]
        self.assertIn("composer", args)
        self.assertIn("create-project", args)

    def test_blocks_on_wait_instead_of_busy_polling(self):
        mock_proc = self._make_mock_proc(0)
        polls = []

        def poll():
            polls.append(1)
            if len(polls) > 3:
                raise AssertionError("busy-waiting on proc.poll()")
            return 0 if mock_proc.wait.called else None

        mock_proc.poll.side_effect = poll
        with patch("post_gen_project.subprocess.Popen", return_value=mock_proc):
            self.assertTrue(run_composer_create_project())
        mock_proc.wait.assert_called_once()


def _install(project_dir, packages):
    for pkg in packages:
        os.makedirs(os.path.join(project_dir, "vendor", pkg))


class TestMissingPackages(unittest.TestCase):
    def test_requires_bref_and_symfony_framework(self):
        for pkg in ("bref/bref", "bref/symfony-bridge", "symfony/framework-bundle"):
            self.assertIn(pkg, REQUIRED_PACKAGES)

    def test_none_missing_when_all_installed(self):
        with tempfile.TemporaryDirectory() as d:
            _install(d, REQUIRED_PACKAGES)
            self.assertEqual(missing_packages(d), [])

    def test_reports_packages_absent_from_vendor(self):
        # What a flex-require failure leaves behind: only symfony/flex.
        with tempfile.TemporaryDirectory() as d:
            _install(d, ["symfony/flex"])
            self.assertEqual(missing_packages(d), list(REQUIRED_PACKAGES))


class TestMain(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def _run_main(self, exit_code):
        proc = MagicMock()
        proc.poll.return_value = exit_code
        proc.__enter__ = lambda s: s
        proc.__exit__ = MagicMock(return_value=False)
        out = io.StringIO()
        with patch("post_gen_project.subprocess.Popen", return_value=proc), \
                contextlib.redirect_stdout(out):
            return main(), out.getvalue()

    def test_succeeds_when_composer_succeeds_and_packages_installed(self):
        _install(".", REQUIRED_PACKAGES)
        code, _ = self._run_main(0)
        self.assertEqual(code, 0)

    def test_fails_when_composer_fails(self):
        code, out = self._run_main(1)
        self.assertNotEqual(code, 0)
        self.assertIn("Composer failed", out)

    def test_fails_when_composer_exits_zero_but_packages_missing(self):
        _install(".", ["symfony/flex"])
        code, out = self._run_main(0)
        self.assertNotEqual(code, 0)
        self.assertIn("bref/bref", out)


if __name__ == "__main__":
    unittest.main()
