import os
import sys
import tempfile
import unittest

import yaml


class _CfnLoader(yaml.SafeLoader):
    """SafeLoader extended to ignore CloudFormation intrinsic function tags."""


_CfnLoader.add_multi_constructor("!", lambda loader, tag_suffix, node: node.value)


def _cfn_yaml_load(content):
    return yaml.load(content, Loader=_CfnLoader)  # noqa: S506


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, PROJECT_ROOT)

from cookiecutter.generate import generate_files

# Bref 3.0: single unified layer per PHP version, no -fpm or console suffixes
BREF_LAYERS = {
    "arm-php-85": {"us-east-1": 22},
    "arm-php-84": {"us-east-1": 23},
    "arm-php-83": {"us-east-1": 24},
    "arm-php-82": {"us-east-1": 25},
    "php-85": {"us-east-1": 55},
    "php-84": {"us-east-1": 56},
    "php-83": {"us-east-1": 57},
    "php-82": {"us-east-1": 58},
}

BASE_CONTEXT = {
    "project_name": "Test Project",
    "project_slug": "test_project",
    "runtime": "provided.al2023",
    "architectures": {"value": ["arm64"]},
    "php_version": "85",
    "aws_region": "us-east-1",
    "_bref_layers": BREF_LAYERS,
    "_extensions": ["extensions.bref_layers.BrefLayersExtension"],
}


def _render(extra=None):
    ctx = {**BASE_CONTEXT, **(extra or {})}
    with tempfile.TemporaryDirectory() as tmpdir:
        generate_files(
            repo_dir=PROJECT_ROOT,
            context={"cookiecutter": ctx},
            output_dir=tmpdir,
            overwrite_if_exists=True,
            accept_hooks=False,
        )
        template_yaml = os.path.join(tmpdir, ctx["project_slug"], "template.yaml")
        with open(template_yaml) as f:
            return f.read()


class TestTemplateRenders(unittest.TestCase):
    def test_renders_without_error(self):
        content = _render()
        self.assertIn("WebFunction", content)
        self.assertIn("ConsoleFunction", content)

    def test_template_yaml_is_valid_yaml(self):
        doc = _cfn_yaml_load(_render())
        self.assertIn("Resources", doc)
        self.assertIn("WebFunction", doc["Resources"])
        self.assertIn("ConsoleFunction", doc["Resources"])

    def test_arm64_uses_arm_prefix_in_layer_names(self):
        content = _render({"architectures": {"value": ["arm64"]}})
        self.assertIn("arm-php-85", content)
        self.assertNotIn("arm-php-85-fpm", content)

    def test_x86_64_omits_arm_prefix(self):
        content = _render({"architectures": {"value": ["x86_64"]}})
        self.assertNotIn("arm-php", content)
        self.assertIn("php-85", content)
        self.assertNotIn("php-85-fpm", content)

    def test_single_php_layer_parameter_only(self):
        doc = _cfn_yaml_load(_render())
        params = doc["Parameters"]
        self.assertIn("PhpLayer", params)
        self.assertNotIn("PhpFpmLayer", params)
        self.assertNotIn("ConsoleLayer", params)

    def test_web_uses_bref_fpm_runtime(self):
        doc = _cfn_yaml_load(_render())
        env = doc["Resources"]["WebFunction"]["Properties"]["Environment"]["Variables"]
        self.assertEqual(env["BREF_RUNTIME"], "Bref\\FpmRuntime\\Main")

    def test_console_uses_bref_runtime_console(self):
        doc = _cfn_yaml_load(_render())
        env = doc["Resources"]["ConsoleFunction"]["Properties"]["Environment"]["Variables"]
        self.assertEqual(env["BREF_RUNTIME"], "Bref\\ConsoleRuntime\\Main")

    def test_both_functions_reference_same_php_layer(self):
        content = _render()
        # Both functions should reference PhpLayer, not PhpFpmLayer or ConsoleLayer
        self.assertNotIn("PhpFpmLayer", content)
        self.assertNotIn("ConsoleLayer", content)

    def test_layer_arn_contains_correct_version(self):
        content = _render()
        self.assertIn(":22", content)  # arm-php-85 version

    def test_architecture_appears_in_output(self):
        content = _render()
        self.assertIn("arm64", content)

    def test_project_name_in_description(self):
        content = _render({"project_name": "My Test App", "project_slug": "my_test_app"})
        self.assertIn("My Test App", content)

    def test_aws_region_in_layer_arns(self):
        content = _render({"aws_region": "us-east-1"})
        self.assertIn("us-east-1", content)

    def test_runtime_in_globals(self):
        doc = _cfn_yaml_load(_render())
        self.assertEqual(doc["Globals"]["Function"]["Runtime"], "provided.al2023")

    def test_console_function_timeout(self):
        doc = _cfn_yaml_load(_render())
        console = doc["Resources"]["ConsoleFunction"]["Properties"]
        self.assertEqual(console["Timeout"], 120)

    def test_web_function_timeout_within_api_gateway_limit(self):
        doc = _cfn_yaml_load(_render())
        web = doc["Resources"]["WebFunction"]["Properties"]
        self.assertEqual(web["Timeout"], 28)

    def test_web_function_has_http_api_event(self):
        doc = _cfn_yaml_load(_render())
        events = doc["Resources"]["WebFunction"]["Properties"]["Events"]
        self.assertEqual(events["DefaultRoute"]["Type"], "HttpApi")

    def test_function_handlers(self):
        res = _cfn_yaml_load(_render())["Resources"]
        self.assertEqual(res["WebFunction"]["Properties"]["Handler"], "public/index.php")
        self.assertEqual(res["ConsoleFunction"]["Properties"]["Handler"], "bin/console")

    def test_log_groups_target_each_function(self):
        res = _cfn_yaml_load(_render())["Resources"]
        for group, fn in (("WebLogGroup", "WebFunction"), ("ConsoleLogGroup", "ConsoleFunction")):
            self.assertEqual(res[group]["Type"], "AWS::Logs::LogGroup")
            self.assertEqual(res[group]["Properties"]["LogGroupName"], f"/aws/lambda/${{{fn}}}")

    def test_no_hello_world_remnants(self):
        self.assertNotIn("HelloWorld", _render())


class TestCookiecutterConfig(unittest.TestCase):
    def setUp(self):
        import json
        with open(os.path.join(PROJECT_ROOT, "cookiecutter.json")) as f:
            self.config = json.load(f)

    def test_composer_json_is_copied_without_render(self):
        # Cookiecutter only honours the exact key name; a typo silently
        # sends composer.json through Jinja.
        self.assertIn("composer.json", self.config.get("_copy_without_render", []))

    def test_php_versions_satisfy_symfony_8_minimum(self):
        # Symfony 8 requires PHP >= 8.4; older Bref layers would fail at runtime.
        for v in self.config["php_version"]:
            self.assertGreaterEqual(int(v), 84, f"php_version {v} is below 8.4")

    def test_bref_package_major_matches_pinned_layer_tag(self):
        # Layers come from the refs/tags pin in hooks/pre_prompt.py; the PHP
        # package must stay on the same major or the runtime and layers diverge.
        import json
        sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))
        from check_bref_release import parse_version, pinned_tag

        with open(os.path.join(PROJECT_ROOT, "hooks", "pre_prompt.py")) as f:
            major = parse_version(pinned_tag(f.read()))[0]
        with open(os.path.join(PROJECT_ROOT, "{{ cookiecutter.project_slug }}", "composer.json")) as f:
            constraint = json.load(f)["flex-require"]["bref/bref"]
        self.assertEqual(constraint, f"^{major}.0")

    def test_no_misspelled_copy_without_render_key(self):
        stray = [k for k in self.config if k.startswith("_copy_without_render") and k != "_copy_without_render"]
        self.assertEqual(stray, [])


if __name__ == "__main__":
    unittest.main()
