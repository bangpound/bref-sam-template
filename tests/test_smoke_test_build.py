import io
import os
import sys
import unittest
import urllib.error
from unittest.mock import patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))

from smoke_test_build import (  # noqa: E402
    SmokeTestFailure,
    _invoke,
    check_console_response,
    check_web_response,
    docker_run_command,
    function_config,
    image_for,
    load_template,
)

BUILT_TEMPLATE = r"""
Globals:
  Function:
    Runtime: "provided.al2023"
    Environment:
      Variables:
        APP_ENV: prod
    Layers:
      - !Ref PhpLayer
Resources:
  WebFunction:
    Type: AWS::Serverless::Function
    Properties:
      Handler: public/index.php
      CodeUri: WebFunction
      Environment:
        Variables:
          BREF_RUNTIME: 'Bref\FpmRuntime\Main'
  ConsoleFunction:
    Type: AWS::Serverless::Function
    Properties:
      Handler: bin/console
      CodeUri: ConsoleFunction
      Environment:
        Variables:
          BREF_RUNTIME: 'Bref\ConsoleRuntime\Main'
  WebLogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: !Sub "/aws/lambda/${WebFunction}"
"""

SYMFONY_404 = '<!DOCTYPE html><html><head><title>An Error Occurred: Not Found</title>'


class TestFunctionConfig(unittest.TestCase):
    def setUp(self):
        self.doc = load_template(BUILT_TEMPLATE)

    def test_reads_handler_and_merges_global_and_function_env(self):
        handler, env = function_config(self.doc, "WebFunction")
        self.assertEqual(handler, "public/index.php")
        self.assertEqual(env, {"APP_ENV": "prod", "BREF_RUNTIME": "Bref\\FpmRuntime\\Main"})

    def test_function_env_overrides_globals(self):
        self.doc["Resources"]["ConsoleFunction"]["Properties"]["Environment"]["Variables"]["APP_ENV"] = "dev"
        _, env = function_config(self.doc, "ConsoleFunction")
        self.assertEqual(env["APP_ENV"], "dev")

    def test_missing_function_is_a_smoke_failure(self):
        with self.assertRaises(SmokeTestFailure):
            function_config(self.doc, "HelloWorldFunction")


class TestImageFor(unittest.TestCase):
    def test_uses_php_version_and_pinned_bref_major(self):
        self.assertEqual(image_for("85", "3.0.17"), "bref/php-85:3")
        self.assertEqual(image_for("84", "4.1.0"), "bref/php-84:4")


class TestDockerRunCommand(unittest.TestCase):
    def test_mounts_code_read_only_publishes_rie_port_and_passes_handler(self):
        cmd = docker_run_command(
            image="bref/php-85:3", code_dir="/b/WebFunction", handler="public/index.php",
            env={"APP_ENV": "prod", "BREF_RUNTIME": "Bref\\FpmRuntime\\Main"},
            host_port=9100, name="smoke-web",
        )
        self.assertEqual(cmd[:3], ["docker", "run", "-d"])
        self.assertIn("/b/WebFunction:/var/task:ro", cmd)
        self.assertIn("127.0.0.1:9100:8080", cmd)
        self.assertIn("BREF_RUNTIME=Bref\\FpmRuntime\\Main", cmd)
        self.assertIn("APP_ENV=prod", cmd)
        self.assertEqual(cmd[-2:], ["bref/php-85:3", "public/index.php"])


class TestCheckWebResponse(unittest.TestCase):
    def test_accepts_symfony_404_page(self):
        check_web_response({"statusCode": 404, "body": SYMFONY_404})

    def test_rejects_fpm_file_not_found(self):
        # What a wrong handler path looks like: FPM's own 404, Symfony never ran.
        with self.assertRaises(SmokeTestFailure):
            check_web_response({"statusCode": 404, "body": "File not found.\n"})

    def test_rejects_server_error(self):
        with self.assertRaises(SmokeTestFailure):
            check_web_response({"statusCode": 500, "body": SYMFONY_404})

    def test_rejects_lambda_error_payload(self):
        with self.assertRaises(SmokeTestFailure):
            check_web_response({"errorType": "Runtime.ExitError", "errorMessage": "boom"})


class TestCheckConsoleResponse(unittest.TestCase):
    def test_accepts_successful_about(self):
        check_console_response({"exitCode": 0, "output": " Symfony   Version  v8.2.0"})

    def test_rejects_nonzero_exit(self):
        with self.assertRaises(SmokeTestFailure):
            check_console_response({"exitCode": 1, "output": "Symfony"})

    def test_rejects_command_failure_payload(self):
        with self.assertRaises(SmokeTestFailure):
            check_console_response({"errorType": "Bref\\ConsoleRuntime\\CommandFailed",
                                    "errorMessage": "x"})

    def test_rejects_output_without_symfony(self):
        with self.assertRaises(SmokeTestFailure):
            check_console_response({"exitCode": 0, "output": ""})


class TestInvoke(unittest.TestCase):
    def test_http_error_from_emulator_fails_fast_with_body(self):
        # RIE answers 502 when the runtime fails to start (e.g. wrong handler);
        # that is a result, not "not listening yet", so do not retry.
        err = urllib.error.HTTPError(
            "http://127.0.0.1:1/x", 502, "Bad Gateway", {}, io.BytesIO(b"runtime exited"))
        with patch("smoke_test_build.urllib.request.urlopen", side_effect=err) as urlopen, \
                patch("smoke_test_build.time.sleep") as sleep:
            with self.assertRaises(SmokeTestFailure) as ctx:
                _invoke(1, {}, timeout=60)
        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()
        self.assertIn("502", str(ctx.exception))
        self.assertIn("runtime exited", str(ctx.exception))

    def test_retries_while_emulator_not_listening(self):
        ok = io.BytesIO(b'{"exitCode": 0}')
        ok.__enter__ = lambda s=ok: s
        ok.__exit__ = lambda *a: False
        with patch("smoke_test_build.urllib.request.urlopen",
                   side_effect=[urllib.error.URLError("refused"), ok]), \
                patch("smoke_test_build.time.sleep"):
            self.assertEqual(_invoke(1, {}, timeout=60), {"exitCode": 0})


if __name__ == "__main__":
    unittest.main()
