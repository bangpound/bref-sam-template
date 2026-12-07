"""Boot a `sam build` output in Bref's public Docker images and invoke it.

Each function's handler and environment (including BREF_RUNTIME) come from the
built template.yaml, so wiring mistakes in the template fail here. The image is
bref/php-<php>:<major>, where <major> is the Bref tag pinned in
hooks/pre_prompt.py, matching the layer the template deploys with.

Usage: uv run python scripts/smoke_test_build.py <project>/.aws-sam/build --php 85
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

import yaml

sys.path.insert(0, os.path.dirname(__file__))
from check_bref_release import _read_pre_prompt, parse_version, pinned_tag  # noqa: E402

INVOKE_PATH = "/2015-03-31/functions/function/invocations"
NOT_FOUND_PATH = "/__smoke-test/not-found"
SYMFONY_404_TITLE = "An Error Occurred: Not Found"


class SmokeTestFailure(Exception):
    pass


class _CfnLoader(yaml.SafeLoader):
    """SafeLoader that ignores CloudFormation intrinsic tags (!Ref, !Sub, ...)."""


_CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def load_template(text: str) -> dict:
    return yaml.load(text, Loader=_CfnLoader)  # noqa: S506


def function_config(doc: dict, name: str) -> tuple:
    """Return (handler, env) for a function, merging Globals env under its own."""
    try:
        props = doc["Resources"][name]["Properties"]
    except KeyError:
        raise SmokeTestFailure(f"{name} not found in built template.yaml")
    global_env = (
        doc.get("Globals", {}).get("Function", {}).get("Environment", {}).get("Variables", {})
    )
    own_env = props.get("Environment", {}).get("Variables", {})
    return props["Handler"], {**global_env, **own_env}


def image_for(php: str, bref_tag: str) -> str:
    return f"bref/php-{php}:{parse_version(bref_tag)[0]}"


def docker_run_command(image, code_dir, handler, env, host_port, name) -> list:
    cmd = ["docker", "run", "-d", "--name", name,
           "-p", f"127.0.0.1:{host_port}:8080",
           "-v", f"{code_dir}:/var/task:ro"]
    for key, value in env.items():
        cmd += ["-e", f"{key}={value}"]
    return cmd + [image, handler]


def check_web_response(resp: dict) -> None:
    if "errorType" in resp:
        raise SmokeTestFailure(f"WebFunction invocation error: {resp}")
    status, body = resp.get("statusCode"), resp.get("body") or ""
    # The bare skeleton has no routes, so Symfony itself must render the 404.
    # FPM's own "File not found." 404 means the handler never reached Symfony.
    if status != 404 or SYMFONY_404_TITLE not in body:
        raise SmokeTestFailure(
            f"WebFunction: expected Symfony 404 page for {NOT_FOUND_PATH}, "
            f"got status {status}: {body[:300]!r}"
        )


def check_console_response(resp: dict) -> None:
    if "errorType" in resp:
        raise SmokeTestFailure(f"ConsoleFunction invocation error: {resp}")
    if resp.get("exitCode") != 0 or "Symfony" not in (resp.get("output") or ""):
        raise SmokeTestFailure(f"ConsoleFunction: 'about' failed: {resp}")


def _web_event() -> dict:
    return {
        "version": "2.0", "routeKey": "$default", "rawPath": NOT_FOUND_PATH,
        "rawQueryString": "", "headers": {"host": "localhost", "accept": "text/html"},
        "requestContext": {
            "http": {"method": "GET", "path": NOT_FOUND_PATH, "protocol": "HTTP/1.1",
                     "sourceIp": "127.0.0.1", "userAgent": "smoke-test"},
            "stage": "$default", "requestId": "smoke", "routeKey": "$default",
            "accountId": "000000000000", "apiId": "smoke", "domainName": "localhost",
            "timeEpoch": 0,
        },
        "isBase64Encoded": False, "body": "",
    }


def _invoke(port: int, event, timeout: float = 60) -> dict:
    data = json.dumps(event).encode()
    deadline = time.monotonic() + timeout
    while True:
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{port}{INVOKE_PATH}", data=data)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as e:
            # The emulator answered: the runtime itself failed (e.g. bad handler).
            body = e.read().decode(errors="replace")[:500]
            raise SmokeTestFailure(f"emulator returned HTTP {e.code}: {body}") from e
        except (urllib.error.URLError, ConnectionError):
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def _run_function(build_dir, doc, name, image, port, event, check) -> None:
    handler, env = function_config(doc, name)
    container = f"smoke-{name.lower()}"
    subprocess.run(["docker", "rm", "-f", container], capture_output=True)
    cmd = docker_run_command(image, os.path.join(build_dir, name), handler, env, port, container)
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    try:
        check(_invoke(port, event))
        print(f"ok: {name} ({handler}, {env.get('BREF_RUNTIME')}) on {image}")
    except Exception:
        subprocess.run(["docker", "logs", container])
        raise
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("build_dir", help="path to .aws-sam/build")
    parser.add_argument("--php", required=True, help="PHP version without dot, e.g. 85")
    args = parser.parse_args(argv)

    build_dir = os.path.abspath(args.build_dir)
    with open(os.path.join(build_dir, "template.yaml")) as f:
        doc = load_template(f.read())
    image = image_for(args.php, pinned_tag(_read_pre_prompt()))
    subprocess.run(["docker", "pull", "-q", "--platform", "linux/amd64", image], check=True)

    try:
        _run_function(build_dir, doc, "WebFunction", image, 9100,
                      _web_event(), check_web_response)
        _run_function(build_dir, doc, "ConsoleFunction", image, 9101,
                      "'about'", check_console_response)
    except SmokeTestFailure as e:
        print(f"SMOKE TEST FAILED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
