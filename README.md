Bref template for SAM CLI
=========================

[Bref][] depends on the serverless framework, but this template uses the [AWS SAM CLI][] instead.

[Bref]: https://bref.sh
[AWS SAM CLI]: https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html

Requirements
------------

- **AWS SAM CLI installed via Homebrew or as a Python package.** This template
  runs Python [cookiecutter hooks][] during `sam init` (to fetch Bref's layer
  list and run Composer). The SAM CLI *native installer* bundles no Python
  interpreter and refuses to run them:

  ```
  Error: Cannot run the template hook pre_prompt.py: this SAM CLI installation
  has no Python interpreter available to run it.
  ```

  Install SAM CLI one of these ways instead:

  ```bash
  brew install aws-sam-cli        # macOS / Linux with Homebrew
  uv tool install aws-sam-cli     # any platform with uv
  pip install aws-sam-cli         # any platform with Python 3
  ```

  Run `sam --version` to confirm which `sam` is on your `PATH`.
- **[Composer][]** on your `PATH`.
- **PHP 8.4 or newer** locally. Composer resolves dependencies against your local
  PHP and `sam build` runs `bin/console` to warm the cache. Ideally use the same
  PHP version you pick for the Lambda layer.

[cookiecutter hooks]: https://cookiecutter.readthedocs.io/en/stable/advanced/hooks.html
[Composer]: https://getcomposer.org

Usage
-----

```bash
sam init --location gh:bangpound/bref-sam-template --output-dir project --name sam-bref-demo --architecture arm64
cd project/sam-bref-demo
sam build
sam deploy
```
