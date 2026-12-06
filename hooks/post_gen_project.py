import os
import sys
import subprocess

COMPOSER_COMMAND = ["composer", "create-project", "--no-interaction"]

# create-project only installs symfony/flex; flex then installs the
# flex-require packages and does not fail create-project if that step fails.
REQUIRED_PACKAGES = ("bref/bref", "bref/symfony-bridge", "symfony/framework-bundle")


def _is_process_successful(proc: subprocess.Popen) -> bool:
    """
    Check if the process was successful.
    :param proc: A Popen object representing the process.
    :return: True if the process was successful, False otherwise.
    """
    return proc.poll() == 0


def _create_subprocess(command: list) -> subprocess.Popen:
    """
    Create a subprocess.

    :param command: List of command strings to be executed in the subprocess.
    :return: A Popen object representing the subprocess.
    """
    return subprocess.Popen(command, stdout=sys.stdout, stderr=sys.stderr)


def run_composer_create_project() -> bool:
    """
    Run the composer create-project command.
    :return: True if the process was successful, False otherwise.
    """
    with _create_subprocess(COMPOSER_COMMAND) as proc:
        proc.wait()
        return _is_process_successful(proc)


def missing_packages(project_dir: str = ".") -> list:
    """
    List REQUIRED_PACKAGES that are not installed under project_dir/vendor.
    """
    return [
        pkg for pkg in REQUIRED_PACKAGES
        if not os.path.isdir(os.path.join(project_dir, "vendor", pkg))
    ]


def main() -> int:
    if not run_composer_create_project():
        print("ERROR: Composer failed.")
        return 1
    missing = missing_packages()
    if missing:
        print("ERROR: Composer did not install: " + ", ".join(missing))
        print("Check the Composer output above (e.g. blocked security advisories).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
