"""Find known local paths for OneDrive catalog subscriptions."""

from pathlib import Path


def windows_folders():
    import winreg

    locations = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\OneDrive\Accounts") as accounts:
            for index in range(winreg.QueryInfoKey(accounts)[0]):
                try:
                    with winreg.OpenKey(accounts, winreg.EnumKey(accounts, index)) as account:
                        locations.append(winreg.QueryValueEx(account, "UserFolder")[0])
                except OSError:
                    continue
    except OSError:
        pass
    return locations


def drive_roots(platform, home, env, registered):
    candidates = []
    if platform == "win32":
        candidates.extend(env.get(k) for k in ("OneDriveCommercial", "OneDriveConsumer", "OneDrive"))
        candidates.extend(registered)
    elif platform != "darwin":
        return []
    bases = [home]
    if platform == "darwin":
        bases.insert(0, home / "Library" / "CloudStorage")
    for base in bases:
        try:
            candidates.extend(p for p in base.iterdir()
                              if p.name.casefold() == "onedrive" or
                              p.name.casefold().startswith(("onedrive-", "onedrive - ")))
        except OSError:
            continue
    roots = []
    for value in candidates:
        try:
            if not value or not Path(value).is_absolute():
                continue
            root = Path(value).resolve(strict=True)
            if root.is_dir() and root not in roots:
                roots.append(root)
        except (OSError, RuntimeError, ValueError):
            continue
    return roots


def synced_folders(roots):
    """Only inspect well-known locations and first-level shared shortcuts."""
    seen = set()
    for root in roots:
        folders = [root, root / "TN-LX" / "Catalogos", root / "Catalogos"]
        try:
            for path in root.iterdir():
                name = path.name.casefold()
                if name.endswith((" - catalogos", " - catálogos")) or name == "catálogos":
                    folders.append(path)
                elif name.endswith(" - tn-lx"):
                    folders.append(path / "Catalogos")
        except OSError:
            pass
        for path in folders:
            try:
                folder = path.resolve(strict=True)
                if folder in seen or not folder.is_relative_to(root):
                    continue
                file = folder / "catalogo.tnlx"
                if file.is_symlink() or not file.is_file():
                    continue
                seen.add(folder)
                yield folder, str(folder.relative_to(root.parent))
            except (OSError, RuntimeError):
                continue
