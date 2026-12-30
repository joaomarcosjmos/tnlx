"""Build the portable zipapp or an installable wheel from the same Vite output."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
MODULES = ["__init__", "apex_lint", "apex_report", "app_config", "cli", "constants", "csv_io", "desktop_actions", "desktop_bridge", "desktop_catalog", "desktop_local", "desktop_management", "doctor", "json_tunnels", "mcp_launcher", "mcp_config", "mcp_server", "state", "private_catalog", "updates", "sessions", "ssh_auth", "tunnel"]

# Bootstrap modules use a separate package so runpy can activate a new tnlx package.
UPDATE_MODULES = (
    "application/updates",
    "domain/release_versions",
    "infrastructure/enterprise",
    "infrastructure/audit",
    "infrastructure/github_releases",
    "infrastructure/https_io",
    "infrastructure/update_cache",
    "infrastructure/update_verification",
)

UPDATE_BOOTSTRAP = """import sys
from _tnlx_bootstrap.application import updates as updater
sys.modules[__name__] = updater
"""

LAYER_MODULES = (
    "application/__init__",
    "application/catalog",
    "application/catalog_management",
    "application/catalog_subscription",
    "application/profiles",
    "application/tunnels",
    "domain/__init__",
    "domain/catalog",
    "domain/errors",
    "domain/tunnels",
    "infrastructure/__init__",
    "infrastructure/vault",
    "infrastructure/csv_catalog",
    "infrastructure/json_catalog",
    "infrastructure/local_approval",
    "infrastructure/local_files",
    "infrastructure/onedrive",
    "infrastructure/openssh",
    "infrastructure/profile_store",
    "infrastructure/sessions",
    "infrastructure/signed_catalog",
    "infrastructure/ssh_auth",
    "interfaces/__init__",
    "interfaces/mcp_policy",
    "interfaces/mcp_updates",
    "interfaces/tunnel_commands",
)

BOOTSTRAP = """import sys
if sys.version_info < (3,10):
    raise SystemExit("TN-LX requires Python 3.10 or later.")
if sys.argv[1:2] == ["--verified-release"]:
    del sys.argv[1]
else:
    try:
        from _tnlx_update import launch
    except ImportError:
        pass
    else:
        launch("APP_VERSION")
if sys.argv[1:2] and sys.argv[1] in ("--mcp", "--mcp-config", "--mcp-check"):
    from tnlx.mcp_launcher import main
    main()
    raise SystemExit(0)
try:
    import psutil
except ImportError:
    raise SystemExit("Install psutil with python -m pip install psutil or use the installer.")
from tnlx.desktop_local import main
main()
"""


def build(ui, target):
    if not (ui / "index.html").is_file():
        raise SystemExit("Execute npm run build primeiro.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as out:
        version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        out.writestr("__main__.py", BOOTSTRAP.replace("APP_VERSION", version))
        out.writestr("_tnlx_update.py", UPDATE_BOOTSTRAP)
        for package in ("", "application/", "domain/", "infrastructure/"):
            out.writestr(f"_tnlx_bootstrap/{package}__init__.py", "")
        for module in UPDATE_MODULES:
            out.write(ROOT.parent / f"src/tnlx/{module}.py", f"_tnlx_bootstrap/{module}.py")
        out.write(ROOT.parent / "LICENSE", "LICENSE")
        for module in (*MODULES, *LAYER_MODULES, *UPDATE_MODULES):
            name = f"tnlx/{module}.py"
            out.write(ROOT.parent / "src" / name, name)
        for file in sorted(ui.rglob("*")):
            if file.is_file() and (
                file == ui / "index.html"
                or (file.parent == ui / "assets" and file.suffix in (".css", ".js"))
            ):
                out.write(file, "ui/" + file.relative_to(ui).as_posix())
    print(target)


def wheel(target):
    # Use a private package so installation leaves tnlx and its CLI untouched.
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        package = stage / "tnlx_local"
        package.mkdir()
        shutil.copyfile(target, package / "app.pyz")
        shutil.copyfile(ROOT.parent / "LICENSE", stage / "LICENSE")
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "__main__.py").write_text(
            "from pathlib import Path\nimport runpy\n\ndef main():\n"
            '    runpy.run_path(str(Path(__file__).with_name("app.pyz")), run_name="__main__")\n'
            'if __name__=="__main__":\n    main()\n',
            encoding="utf-8",
        )
        (stage / "pyproject.toml").write_text(
            f"""
[build-system]
requires = ["setuptools>=70", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "tnlx-local"
version = "{version}"
requires-python = ">=3.10"
dependencies = ["psutil>=5.9", "cryptography>=41"]

[project.optional-dependencies]
mcp = ["mcp>=1.12,<2"]

[project.scripts]
tnlx-local = "tnlx_local.__main__:main"

[tool.setuptools.package-data]
tnlx_local = ["app.pyz"]
""",
            encoding="utf-8",
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--wheel-dir",
                str(target.parent.resolve()),
                str(stage),
            ],
            check=True,
        )


def sign(target):
    """Read an Ed25519 seed on stdin, never from a tracked file or CLI argument."""
    import base64
    import hashlib

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    sys.path.insert(0, str(ROOT.parent / "src"))
    from tnlx.application.updates import verify

    seed = base64.b64decode(sys.stdin.buffer.readline().strip(), validate=True)
    key = Ed25519PrivateKey.from_private_bytes(seed)
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    message = f"tnlx-v1 {version} {digest}".encode()
    record = message + b" " + key.sign(message).hex().encode()
    verify(record)
    target.with_name("tnlx.sig").write_bytes(record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ui", type=Path, default=ROOT / "dist")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "tnlx-local.pyz")
    parser.add_argument("--wheel", action="store_true")
    parser.add_argument("--sign", action="store_true")
    args = parser.parse_args()
    build(args.ui, args.output)
    if args.sign:
        sign(args.output)
    if args.wheel:
        wheel(args.output)
