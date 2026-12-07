import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))

from check_bref_release import (  # noqa: E402
    latest_release,
    main,
    parse_version,
    pinned_tag,
)


def _response(payload):
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__ = lambda s: s
    resp.__exit__ = MagicMock(return_value=False)
    return resp


class TestPinnedTag(unittest.TestCase):
    def test_extracts_tag_from_pre_prompt_source(self):
        src = 'if __name__ == "__main__":\n    populate_layer_choices("refs/tags/3.0.1")\n'
        self.assertEqual(pinned_tag(src), "3.0.1")

    def test_reads_the_real_pre_prompt_hook(self):
        with open(os.path.join(PROJECT_ROOT, "hooks", "pre_prompt.py")) as f:
            self.assertRegex(pinned_tag(f.read()), r"^\d+\.\d+\.\d+$")

    def test_raises_when_no_pin_found(self):
        with self.assertRaises(ValueError):
            pinned_tag('populate_layer_choices("refs/heads/main")')


class TestParseVersion(unittest.TestCase):
    def test_orders_numerically_not_lexically(self):
        self.assertLess(parse_version("3.0.9"), parse_version("3.0.17"))

    def test_accepts_v_prefix(self):
        self.assertEqual(parse_version("v3.0.17"), (3, 0, 17))


class TestLatestRelease(unittest.TestCase):
    def test_returns_tag_name_from_github_latest_release(self):
        with patch("check_bref_release.urllib.request.urlopen",
                   return_value=_response({"tag_name": "3.0.17"})) as urlopen:
            self.assertEqual(latest_release(), "3.0.17")
        request = urlopen.call_args[0][0]
        self.assertEqual(
            request.full_url, "https://api.github.com/repos/brefphp/bref/releases/latest"
        )

    def test_sends_github_token_when_available(self):
        with patch.dict(os.environ, {"GITHUB_TOKEN": "t0k"}), \
                patch("check_bref_release.urllib.request.urlopen",
                      return_value=_response({"tag_name": "3.0.17"})) as urlopen:
            latest_release()
        self.assertEqual(urlopen.call_args[0][0].get_header("Authorization"), "Bearer t0k")


class TestMain(unittest.TestCase):
    def _run(self, pinned, latest):
        out = io.StringIO()
        with patch("check_bref_release._read_pre_prompt",
                   return_value=f'populate_layer_choices("refs/tags/{pinned}")'), \
                patch("check_bref_release.latest_release", return_value=latest), \
                redirect_stdout(out):
            return main(), out.getvalue()

    def test_passes_when_pin_is_latest(self):
        code, out = self._run("3.0.17", "3.0.17")
        self.assertEqual(code, 0)
        self.assertIn("3.0.17", out)

    def test_fails_and_names_both_versions_when_newer_release_exists(self):
        code, out = self._run("3.0.1", "3.0.17")
        self.assertEqual(code, 1)
        self.assertIn("3.0.1", out)
        self.assertIn("3.0.17", out)
        self.assertIn("hooks/pre_prompt.py", out)

    def test_passes_when_pin_is_ahead_of_latest(self):
        code, _ = self._run("3.1.0", "3.0.17")
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
