import os
import stat
import sys
import tempfile
import unittest

import yaml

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

CONTEXT = {
    "project_name": "My SAM Project",
    "project_slug": "my_sam_project",
    "runtime": "provided.al2023",
    "architectures": {"value": ["arm64"]},
    "php_version": "85",
    "aws_region": "us-east-1",
    "_bref_layers": BREF_LAYERS,
    "_extensions": ["extensions.bref_layers.BrefLayersExtension"],
}


class TestProjectCreation(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        generate_files(
            repo_dir=PROJECT_ROOT,
            context={"cookiecutter": CONTEXT},
            output_dir=self.tmpdir,
            overwrite_if_exists=True,
            accept_hooks=False,
        )
        self.project = os.path.join(self.tmpdir, CONTEXT["project_slug"])

    def _path(self, *parts):
        return os.path.join(self.project, *parts)

    def _load_template_yaml(self):
        with open(self._path("template.yaml")) as f:
            return _cfn_load(f.read())

    # --- File presence ---

    def test_template_yaml_exists(self):
        self.assertTrue(os.path.isfile(self._path("template.yaml")))

    def test_makefile_exists(self):
        self.assertTrue(os.path.isfile(self._path("Makefile")))

    def test_composer_json_exists(self):
        self.assertTrue(os.path.isfile(self._path("composer.json")))

    def test_composer_json_targets_symfony_8_2(self):
        # 8.0 is EOL and every 8.0.x is blocked by Composer security advisories.
        import json
        with open(self._path("composer.json")) as f:
            self.assertEqual(json.load(f)["extra"]["symfony"]["require"], "8.2.*")

    def test_readme_exists(self):
        self.assertTrue(os.path.isfile(self._path("README.md")))

    def test_remote_console_exists(self):
        self.assertTrue(os.path.isfile(self._path("bin", "remote-console")))

    def test_remote_console_is_executable(self):
        path = self._path("bin", "remote-console")
        mode = os.stat(path).st_mode
        self.assertTrue(mode & stat.S_IXUSR, "bin/remote-console is not executable")

    # --- template.yaml structure ---

    def test_template_yaml_has_web_function(self):
        self.assertIn("WebFunction", self._load_template_yaml()["Resources"])

    def test_template_yaml_has_console_function(self):
        self.assertIn("ConsoleFunction", self._load_template_yaml()["Resources"])

    def test_web_function_has_http_api_event(self):
        events = self._load_template_yaml()["Resources"]["WebFunction"]["Properties"]["Events"]
        self.assertEqual(events["DefaultRoute"]["Type"], "HttpApi")

    def test_console_function_timeout_is_120(self):
        timeout = self._load_template_yaml()["Resources"]["ConsoleFunction"]["Properties"]["Timeout"]
        self.assertEqual(timeout, 120)

    def test_both_functions_use_makefile_build(self):
        doc = self._load_template_yaml()
        for fn in ("WebFunction", "ConsoleFunction"):
            method = doc["Resources"][fn]["Metadata"]["BuildMethod"]
            self.assertEqual(method, "makefile", f"{fn} BuildMethod is not makefile")

    def test_only_php_layer_parameter_exists(self):
        params = self._load_template_yaml()["Parameters"]
        self.assertIn("PhpLayer", params)
        self.assertNotIn("PhpFpmLayer", params)
        self.assertNotIn("ConsoleLayer", params)

    def test_web_uses_bref_fpm_runtime(self):
        env = self._load_template_yaml()["Resources"]["WebFunction"]["Properties"]["Environment"]["Variables"]
        self.assertEqual(env["BREF_RUNTIME"], "Bref\\FpmRuntime\\Main")

    def test_console_uses_bref_runtime_console(self):
        env = self._load_template_yaml()["Resources"]["ConsoleFunction"]["Properties"]["Environment"]["Variables"]
        self.assertEqual(env["BREF_RUNTIME"], "Bref\\ConsoleRuntime\\Main")

    # --- .gitignore ---

    def test_gitignore_exists(self):
        self.assertTrue(os.path.isfile(self._path(".gitignore")))

    def test_gitignore_excludes_vendor(self):
        with open(self._path(".gitignore")) as f:
            content = f.read()
        self.assertIn("vendor/", content)

    def test_gitignore_excludes_sam_build_dir(self):
        with open(self._path(".gitignore")) as f:
            content = f.read()
        self.assertIn(".aws-sam/", content)

    # --- Makefile ---

    def test_makefile_has_build_targets(self):
        with open(self._path("Makefile")) as f:
            content = f.read()
        self.assertIn("build-WebFunction:", content)
        self.assertIn("build-ConsoleFunction:", content)

    def _makefile(self):
        with open(self._path("Makefile")) as f:
            return f.read()

    def test_makefile_phony_lists_sam_build_targets(self):
        phony = [
            line for line in self._makefile().splitlines() if line.startswith(".PHONY:")
        ]
        self.assertEqual(len(phony), 1, ".PHONY should be declared once")
        targets = phony[0].split(":", 1)[1].split()
        for target in ("all", "build", "validate", "deploy", "artifact",
                       "protobuild", "build-WebFunction", "build-ConsoleFunction"):
            self.assertIn(target, targets)

    def test_makefile_has_no_hello_world_remnants(self):
        self.assertNotIn("HelloWorld", self._makefile())

    def test_makefile_recipes_avoid_bash_only_builtins(self):
        # make runs recipes with /bin/sh; on Debian/Ubuntu (e.g. sam build
        # --use-container, CI) that is dash, which lacks pushd/popd.
        content = self._makefile()
        self.assertNotIn("pushd", content)
        self.assertNotIn("popd", content)


class _CfnLoader(yaml.SafeLoader):
    pass


_CfnLoader.add_multi_constructor("!", lambda loader, tag_suffix, node: node.value)


def _cfn_load(content):
    return yaml.load(content, Loader=_CfnLoader)  # noqa: S506


if __name__ == "__main__":
    unittest.main()
