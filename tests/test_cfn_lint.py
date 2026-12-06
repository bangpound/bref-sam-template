"""Lint every rendered template.yaml with cfn-lint (the engine behind
`sam validate --lint`). Catches SAM/CloudFormation structural errors that the
YAML-shape assertions in test_template.py do not: invalid event types,
dangling !Ref/!GetAtt/!Sub targets, schema violations."""

import itertools
import os
import sys
import unittest

from cfnlint.api import ManualArgs, lint

sys.path.insert(0, os.path.dirname(__file__))
from test_template import _render  # noqa: E402

ARCHITECTURES = ("arm64", "x86_64")
PHP_VERSIONS = ("85", "84", "83", "82")
REGION = "us-east-1"


class TestRenderedTemplateLints(unittest.TestCase):
    def test_every_arch_and_php_combination_lints_clean(self):
        for arch, php in itertools.product(ARCHITECTURES, PHP_VERSIONS):
            with self.subTest(arch=arch, php=php):
                content = _render({
                    "architectures": {"value": [arch]},
                    "php_version": php,
                    "aws_region": REGION,
                })
                matches = lint(content, config=ManualArgs(regions=[REGION]))
                self.assertEqual(
                    [], [f"{m.rule.id} line {m.linenumber}: {m.message}" for m in matches]
                )


if __name__ == "__main__":
    unittest.main()
