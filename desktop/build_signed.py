"""Build and validate native distributions using a provisioned signing workstation."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TAURI = ROOT / "src-tauri"
CLI = ROOT / "node_modules/@tauri-apps/cli/tauri.js"
TIMESTAMP = "http://timestamp.digicert.com"


def settings(platform, env):
    if platform == "win32":
        thumb = env.get("TNLX_CERT_THUMBPRINT", "")
        if not re.fullmatch("[a-fA-F0-9]{40}", thumb):
            raise ValueError("Set TNLX_CERT_THUMBPRINT to a code signing certificate thumbprint.")
        return {
            "windows": {
                "certificateThumbprint": thumb,
                "digestAlgorithm": "sha256",
                "timestampUrl": TIMESTAMP,
            }
        }
    if platform == "darwin":
        name = env.get("APPLE_SIGNING_IDENTITY", "")
        if not re.fullmatch(r"Developer ID Application: [^\r\n]+ \([A-Z0-9]{10}\)", name):
            raise ValueError("Select an installed Developer ID Application identity.")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", env.get("TNLX_NOTARY_PROFILE", "")):
            raise ValueError("Set TNLX_NOTARY_PROFILE to an existing notarytool keychain profile.")
        return {"macOS": {"signingIdentity": name, "hardenedRuntime": True}}
    raise ValueError("Use a Windows or macOS build host.")


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def verify_windows(path, thumb):
    run("signtool", "verify", "/pa", "/all", path)
    # Pass paths through the environment so PowerShell never evaluates file names.
    script = (
        "$s = Get-AuthenticodeSignature -LiteralPath $env:TNLX_VERIFY_PATH; "
        "if ($s.Status -ne 'Valid' -or !$s.TimeStamperCertificate -or "
        f"$s.SignerCertificate.Thumbprint -ne '{thumb}') {{ exit 1 }}"
    )
    os.environ["TNLX_VERIFY_PATH"] = str(path)
    run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script)


def notarize(path, profile):
    run("xcrun", "notarytool", "submit", path, "--keychain-profile", profile, "--wait")
    run("xcrun", "stapler", "staple", path)
    run("xcrun", "stapler", "validate", path)


def one(folder, pattern):
    files = list(folder.glob(pattern))
    if len(files) != 1:
        raise ValueError(f"Expected one fresh {pattern} artifact.")
    return files[0]


def build():
    config = settings(sys.platform, os.environ)
    windows = sys.platform == "win32"
    # Sign the helper and its Python dependencies before Tauri bundles it.
    if not windows:
        os.environ["TNLX_MAC_ENGINE_IDENTITY"] = config["macOS"]["signingIdentity"]
    run(sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "tnlx_engine.spec")
    host = next(
        line.split(": ", 1)[1]
        for line in subprocess.check_output(["rustc", "-vV"], text=True).splitlines()
        if line.startswith("host: ")
    )
    helper = TAURI / "binaries" / ("tnlx-engine-" + host + (".exe" if windows else ""))
    if windows:
        thumb = config["windows"]["certificateThumbprint"]
        run(
            "signtool",
            "sign",
            "/sha1",
            thumb,
            "/fd",
            "SHA256",
            "/tr",
            TIMESTAMP,
            "/td",
            "SHA256",
            helper,
        )
        verify_windows(helper, thumb)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        os.environ["CARGO_TARGET_DIR"] = str(folder / "target")
        release = folder / "target" / "release"
        override = folder / "signing.json"
        override.write_text(json.dumps({"bundle": config}), encoding="utf8")
        run("node", CLI, "build", "--config", override, "--bundles", "nsis" if windows else "app")
        if windows:
            out = one(release / "bundle/nsis", "*.exe")
            for path in (release / "tnlx-desktop.exe", release / "tnlx-engine.exe", out):
                verify_windows(path, thumb)
        else:
            profile = os.environ["TNLX_NOTARY_PROFILE"]
            app = one(release / "bundle/macos", "*.app")
            run("codesign", "--verify", "--deep", "--strict", app)
            archive = folder / "app.zip"
            run("ditto", "-c", "-k", "--keepParent", app, archive)
            run("xcrun", "notarytool", "submit", archive, "--keychain-profile", profile, "--wait")
            run("xcrun", "stapler", "staple", app)
            run("xcrun", "stapler", "validate", app)
            run("spctl", "--assess", "--type", "execute", app)
            version = json.loads((ROOT / "package.json").read_text())["version"]
            out = folder / f"tnlx-desktop-{version}-{host}.dmg"
            run("hdiutil", "create", "-format", "UDZO", "-srcfolder", app, out)
            run("codesign", "--sign", config["macOS"]["signingIdentity"], "--timestamp", out)
            run("codesign", "--verify", "--strict", out)
            notarize(out, profile)
        dest = ROOT / "dist" / "signed"
        dest.mkdir(exist_ok=True, parents=True)
        shutil.copy2(out, dest / out.name)
        print(dest / out.name)


if __name__ == "__main__":
    try:
        build()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
