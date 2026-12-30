<div align="center">

<img src="desktop/src-tauri/icons/icon.png" width="76" alt="TN-LX logo">

# TN-LX

**Manage SSH tunnels by service and environment.**

Connect from the desktop, automate with the CLI, or give an MCP assistant limited access to your local profile.

[![Version 1.7.0](https://img.shields.io/badge/version-1.7.0-2563eb?style=flat-square)](pyproject.toml)
[![Windows and macOS](https://img.shields.io/badge/portable-Windows%20%7C%20macOS-334155?style=flat-square)](#quick-start)
[![MCP access levels](https://img.shields.io/badge/MCP-5%20access%20levels-6d28d9?style=flat-square)](#mcp-permissions)
[![MIT license](https://img.shields.io/badge/license-MIT-0f766e?style=flat-square)](LICENSE)
[![Maintained by João Silva](https://img.shields.io/badge/maintainer-Jo%C3%A3o%20Silva-172554?style=flat-square&logo=github)](https://github.com/joaomarcosjmos)

[**Download**](https://github.com/joaomarcosjmos/tnlx/releases/latest) · [Quick start](#quick-start) · [SSH setup](#ssh-setup) · [Catalogs](#catalogs) · [MCP](#mcp-permissions) · [CLI](#command-line) · [Architecture](#architecture) · [Security](#enterprise-security) · [Troubleshooting](#troubleshooting)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="desktop/preview-dark.png">
  <img src="desktop/preview-light.png" width="100%" alt="TN-LX dashboard with eight example tunnels across four environments. Three are active, four are inactive and one has a port conflict.">
</picture>

<sub>Sample catalog · <a href="desktop/preview-light.png">Light theme</a> · <a href="desktop/preview-dark.png">Midnight theme</a></sub>

</div>

## Quick start

If you want to connect a database client to a service behind an SSH server, TN-LX keeps track of the local port, the destination and the SSH process. For example, connecting **LAB / PostgreSQL** makes the database available to your client at `127.0.0.1:15432`.

### 1. Download and launch

Open [GitHub Releases](https://github.com/joaomarcosjmos/tnlx/releases) and download the ZIP for your computer under **Assets**. Extract the entire folder before opening the launcher. GitHub’s **Code** menu provides the source tree for [development](#development).

| Platform | Release asset | Double-click | Runtime |
| --- | --- | --- | --- |
| Windows x64 or ARM64 | `TN-LX-Windows.zip` | `Start Windows.cmd` | Python is bundled. |
| macOS Intel or Apple Silicon | `TN-LX-Mac.zip` | `Start Mac.command` | Bundled uv prepares Python in your account. The first launch needs internet access. |

The portable app opens a local browser tab. Keep the terminal open while you work. If your device blocks the launcher, ask your IT team to review the package. On Linux, follow the [source setup](#development).

**Interface language** · Open **Appearance** and choose **Language**. Automatic mode follows the browser or desktop webview language. English (US) is the fallback. You can switch instantly to English (US), Portuguese (Portugal), Portuguese (Brazil) or Spanish (Spain). Select **Automatic** to follow the system again.

The portable launcher keeps this preference in your user data folder across port changes. The native app uses its own local storage. Neither changes SSH profiles, service names or catalog files. CLI commands, MCP identifiers and technical documentation remain in English.

### 2. Open your profile

- **First use** · Select **Create configuration** to start with an empty list. If your team gave you a CSV, select **Choose CSV**.
- **Existing installation** · Keep your profile folder. If prompted, select **Choose profile** and locate the folder containing `app_config.json`.
- **Team catalog** · If the app detects a signed catalog, [verify the source](#private-catalogs-on-onedrive) before importing it.

### 3. Connect a service

1. Open **Management** and select **SSH settings**. [Configure your SSH server](#ssh-setup), then select **Review changes** and **Confirm changes**.
2. Select an existing service or choose **New tunnel**. Use **Local** to save a personal entry. The [example catalog](#catalogs) explains each field.
3. Select **Connect**. Once the service is **Active**, click the port number to copy it. Use the link icon to choose a host and port, HTTP or HTTPS. The globe copies an HTTP URL.
4. For databases and other TCP services, paste the address into your service client. For a web service, use **Open in browser** after connecting.
5. Select **Disconnect** when finished. Independent SSH processes can continue running after **End session** or after you close the browser.

> [!TIP]
> Use **Ctrl+K** or **⌘ K** to search, **F5** to reload, and **F1** for **Help and tour**. Select a status card to filter the list. Select it again to clear the filter.

## SSH setup

You need OpenSSH, permission to use a bastion, and access to your organization’s network or VPN when required. A bastion is the SSH server that connects to the destination on your behalf.

**Before connecting**, verify the bastion’s fingerprint with its administrator and follow your organization’s process to trust the server key in OpenSSH’s `known_hosts`. Separately, register your **public user key** with the server or your organization’s identity service.

| Your current setup | What to enter in **Management** under **SSH settings** |
| --- | --- |
| You run `ssh lab-jump` | Select the detected alias or enter `lab-jump`. You can enter aliases from included SSH files manually. |
| You run `ssh alex@bastion.example.test` | Enter `alex@bastion.example.test` in **SSH server**. |
| You use a specific private key | Under **SSH key**, select **Choose file during review**. Choose the private key on this computer when prompted. |
| Your key has a passphrase | Unlock it locally in your system agent. Enable **Use SSH agent** for the profile. |
| Some environments use different servers | Expand **Servers by group** and set the exceptions. Other groups inherit the default server. |

TN-LX uses OpenSSH in batch mode. It binds its local forwards to `127.0.0.1`, disables agent forwarding and requires a trusted server key. A changed server key stops the connection. Confirm the new fingerprint with the administrator before updating your trust settings.

> [!IMPORTANT]
> Keep private keys and passphrases on your device. Treat the browser session URL as private. It contains a session credential.

## Catalogs

A catalog is a UTF-8 CSV with five fields separated by semicolons. The example uses fictional destinations. Replace them with services your bastion can reach.

```csv
# group;service;local_port;remote_ip;remote_port
LAB;API;18080;api.example.test;8080
LAB;PostgreSQL;15432;db.example.test;5432
TEST;API;28080;api-test.example.test;8080
```

The pair **group + service** identifies a tunnel. Assign a unique local port to each connection you want to run at the same time. For the second row, OpenSSH forwards traffic from `127.0.0.1:15432` to `db.example.test:5432`. Sign in to PostgreSQL using your database credentials.

### Choose the right operation

| Goal | Action in **Management** | Effect |
| --- | --- | --- |
| Use a different list | **Open CSV** | Switches the current session to that file. To remember it, open **SSH settings**, expand **Startup and refresh settings** and select **Use this CSV at startup**. |
| Refresh an edited file | **Reload CSV** | Reads the file again and keeps existing connections open. |
| Add one service | **New tunnel** | Saves a personal or shared entry after review. |
| Merge a team update | **Update catalog** | Previews additions, duplicates and conflicts. **Apply update** adds only new entries to your local overlay. |
| Replace one layer | **Import JSON** | Replaces the selected file after review. Check removals and the destination before confirming. |
| Recover a previous file | **Restore backup** | Reviews the last available `.bak` copy before restoring it. |

**Update catalog** accepts a UTF-8 CSV or TXT file, or a ZIP containing one catalog. The limit is 512 KiB and 1,000 tunnels. Existing entries take precedence. Review skipped conflicts manually. Remote CSV sync and monitoring webhooks require HTTPS.

<details>
<summary><strong>JSON example and profile locations</strong></summary>

**Import JSON** accepts one object or an array. Legacy Portuguese field names are supported.

```json
[
  {
    "group": "LAB",
    "service": "PostgreSQL",
    "local_port": 15432,
    "remote_ip": "db.example.test",
    "remote_port": 5432
  }
]
```

| Platform | Default user profile |
| --- | --- |
| Windows | `%APPDATA%\tnlx` |
| macOS | `~/Library/Application Support/tnlx` |
| Linux | `$XDG_CONFIG_HOME/tnlx` or `~/.config/tnlx` |

The profile stores preferences, SSH references and MCP permissions in `app_config.json`. The default base catalog is `tuneis.csv`. A personal overlay sits next to its base file, so `team.csv` uses `team.local.csv`. Personal rows take precedence for the same group and service. Keep both files in a location appropriate for their contents.

</details>

### Private catalogs on OneDrive

1. Sync the authorized folder to your computer. Confirm that `catalogo.tnlx` appears in File Explorer or Finder. A browser-only share requires a local copy or a manual CSV update.
2. In **Management**, open **Private catalog**. Select **Search OneDrive** or **Choose folder**. Check the account and folder if several catalogs appear.
3. Compare the SHA-256 fingerprint with the catalog owner through a separate channel. If it matches, select **View changes** and **Set up and add**. If all entries already exist, choose **Set up catalog**. For a manually selected folder, use **Confirm key**.
4. While the list is open, TN-LX checks the file every minute. Select **Check now** to refresh immediately. Choose **View changes** and **Add** to import new entries. Connections start only when requested.

Each subscription belongs to a profile and CSV. **Disconnect sync** keeps previously imported tunnels. A signature verifies the source and integrity of the catalog. Its contents remain readable, so restrict folder access to authorized users.

<details>
<summary><strong>Discovery paths and publishing a team catalog</strong></summary>

The portable app checks the OneDrive root, `TN-LX/Catalogos`, `Catalogos` and recognized first-level shared shortcuts such as `Owner - Catalogos`. Use **Choose folder** for other layouts.

From a [development environment](#development), supply a dedicated 32-byte Ed25519 private key encoded as Base64 through protected standard input from a secret manager.

```sh
python -m tnlx.private_catalog team.csv 1 output
```

Increment the integer version for each publication. Distribute only `output/catalogo.tnlx` in the restricted folder. Keep the signing key outside the synced folder and separate from the application release key. Share the printed fingerprint through another channel.

</details>

## MCP permissions

The Model Context Protocol (MCP) lets an assistant use TN-LX tools over local standard input and output. You can keep the dashboard open to see connection changes.

### Connect a client

1. Open TN-LX and confirm the selected profile and startup CSV.
2. Open **Assistants** in the extracted ZIP. Run `Set up MCP Windows.cmd` or `Set up MCP Mac.command`.
3. The terminal prints the folder containing your generated examples. Merge the `tnlx` entry into your client configuration, keeping existing servers.
4. Restart the client and confirm that it lists the `tnlx` server. Try the diagnostic request below.

| Client | Generated file | Entry to copy |
| --- | --- | --- |
| Claude Code or Cursor | `mcp.json` | `mcpServers.tnlx` |
| VS Code | `vscode.json` | `servers.tnlx` |
| Clients using TOML | `mcp.toml` | `[mcp_servers.tnlx]` |

> Use the TN-LX MCP tools to run `setup_status` and `ssh_diagnose_local`. Tell me what I need to configure. Keep the check local, leave tunnels disconnected and never ask for key contents or passphrases.

### Set access by environment

In **Management**, choose **MCP permissions**. Select a level for each environment, then choose **Review changes** and **Confirm changes**. Reconnect your MCP client to refresh its tool list.

| Level | What the assistant can do |
| --- | --- |
| **Disabled** | The environment is excluded from MCP tools and totals. |
| **Diagnostics** | Check local SSH setup and view aggregate counts. This is the default for a fresh installation. |
| **Read only** | Also see service names and connection states. |
| **Operate** | Also connect and disconnect tunnels with local approval. |
| **Manage** | Also propose changes to SSH settings and the local catalog. Saving requires local approval. |

<p align="center">
  <img src="desktop/preview-mcp.png" width="920" alt="MCP permissions example with Manage for LAB, Operate for TEST, Read only for STAGE and Disabled for PROD">
</p>

The screenshot shows one possible policy. Once you save a policy, newly discovered groups start disabled. Previously configured groups remain editable when you switch catalogs. To turn off MCP tools for the entire profile, disable every group.

Access reductions apply on the next request and when a pending action returns from local approval. Global SSH changes require **Manage** for all affected groups. The assistant cannot grant itself access through these tools. If the approval window cannot open or times out, TN-LX declines the action.

<details>
<summary><strong>Tool reference and client limits</strong></summary>

| Minimum level | Tools |
| --- | --- |
| Diagnostics | `setup_status`, `config_get`, `ssh_diagnose_local`, `tunnels_status`, `app_version`, `app_check_update` |
| Read only | `tunnels_list` |
| Operate | `tunnel_up`, `tunnel_down` |
| Manage | `config_prepare`, `tunnels_prepare`, `config_apply`, `config_cancel` |
| [Application update permission](#update-from-an-mcp-client) | `app_update` |

The server advertises tools for the highest permitted level and checks the requested environment on each operation. Each new proposal replaces the previous one. Review the actual destinations and settings in the local confirmation window.

Existing client settings apply until you save your first policy. For legacy profiles, interactive access requires both `TNLX_MCP_MODE=interactive` and an explicit `TNLX_MCP_ALLOWED_GROUPS` list. Once a profile policy exists, client restrictions still apply. Set `TNLX_MCP_MODE=diagnostic` to cap a client at Diagnostics. `TNLX_MCP_BLOCK_GROUPS` takes precedence over the allowlist.

From a [development environment](#development) with the MCP extra installed, run the following after building the portable app.

```sh
python desktop/dist/tnlx-local.pyz --mcp-config json
python desktop/dist/tnlx-local.pyz --mcp-check
```

Replace `json` with `vscode` or `toml` as needed. Append `--profile PATH` to both commands to target a specific profile. The installed server entry point is `tnlx-mcp`. Generated examples contain local paths and belong on your computer.

</details>

Use a client approved for the data it receives. The client can send prompts and tool results to its model provider. MCP permissions apply to TN-LX tools. Separate shell permissions and the bastion’s access rules still matter.

## Command line

Install the [Python project](#development) to use `tnlx`. For the sample catalog saved as `team.csv`, start with local checks.

```sh
tnlx list -f team.csv -g LAB
tnlx status -f team.csv --json
tnlx doctor -f team.csv
tnlx which 15432 -f team.csv
```

After replacing the example hosts with approved destinations and configuring SSH, connect a single service, test its local TCP port and disconnect it.

```sh
tnlx up LAB/PostgreSQL -f team.csv
tnlx check LAB/PostgreSQL -f team.csv
tnlx down LAB/PostgreSQL -f team.csv
```

Omitting the service in `up` or `down` targets the entire group. Use `tnlx doctor --verify-host` for an explicit SSH authentication test. Run `tnlx --help` for all commands.

## Architecture

![React 19](https://img.shields.io/badge/React-19-172554?style=flat-square&logo=react)
![TypeScript 5.9](https://img.shields.io/badge/TypeScript-5.9-3178c6?style=flat-square&logo=typescript&logoColor=white)
![Tauri 2](https://img.shields.io/badge/Tauri-2-155e75?style=flat-square&logo=tauri)
![Rust](https://img.shields.io/badge/Rust-native-334155?style=flat-square&logo=rust)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-1d4ed8?style=flat-square&logo=python&logoColor=white)
![OpenSSH](https://img.shields.io/badge/OpenSSH-SSH-0f766e?style=flat-square)

```mermaid
flowchart TB
    Browser["Portable React interface"] -->|Loopback HTTP| Local["Local server"]
    Desktop["Native React interface"] -->|IPC| Tauri["Tauri 2"]
    Tauri -->|Standard I/O| Engine["Python engine"]
    Local --> Engine
    Client["Assistant"] -->|MCP over stdio| Policy["MCP access policy"]
    Policy -->|Read| Core["Tunnel and catalog operations"]
    Policy -->|Change| Approval["Local approval"]
    Approval --> Core
    Engine --> Core
    CLI["Command line"] --> Core
    Core --> Profile["Local profile and CSV files"]
    Core --> SSH["OpenSSH"]
    SSH --> Bastion["Bastion"]
    Bastion --> Service["Destination service"]
```

The [portable server](src/tnlx/desktop_local.py) binds to a random port on `127.0.0.1` and validates the host, origin and session token. The [native desktop](desktop/src-tauri/src/engine.rs) communicates with a helper process through Tauri. Both use the compiled React interface. The separate legacy `tnlx web` command loads some JavaScript from third-party servers.

| Layer | Responsibility |
| --- | --- |
| [Interfaces](src/tnlx/interfaces) | CLI and MCP tunnel commands, environment access checks |
| [Application](src/tnlx/application) | Tunnel lifecycle, profile changes, catalog previews and updates |
| [Domain](src/tnlx/domain) | Catalog validation, overlay rules and version comparison |
| [Infrastructure](src/tnlx/infrastructure) | OpenSSH, session ownership, local files, signature verification and OneDrive discovery |

The [session manager](src/tnlx/infrastructure/sessions.py) coordinates operations by port and verifies ownership before stopping a process. **External** means TN-LX could not establish ownership of an existing forward.

## Updates

The portable Windows and macOS launchers check [stable releases](https://github.com/joaomarcosjmos/tnlx/releases/latest) on startup. During a session, TN-LX checks every 15 minutes and when the window regains focus after at least five minutes since the last check. The [updater](src/tnlx/application/updates.py) verifies the Ed25519 signature on the manifest and the SHA-256 digest of the program. The update request does not include your catalog.

- **Check manually** · Open **Management**, expand **TN-LX application** and select **Check version**.
- **Install now** · Click **Update** next to the version or **Update now** in the notice. Review active connections before confirming the restart. The session opens in a new tab.
- **Install later** · Choose **Later**. The launcher applies the verified update at the next start.

The portable update covers the React interface and Python engine. Private catalogs have their [own update process](#private-catalogs-on-onedrive). For launcher or runtime changes, or installations older than 1.3.0, extract the new ZIP into a separate folder and reuse your profile. Regenerate MCP configuration if the client points to an old launcher.

### Update from an MCP client

The portable MCP server on Windows and macOS checks the signed stable manifest in the background when it starts and every 15 minutes. A successful tool response can include an `app_update` field alongside the usual result. The assistant can surface the notice on your next interaction. There is no browser window or unsolicited chat message.

> Check for a TN-LX application update. Tell me the running version, the available version and whether a restart is pending. Ask before downloading anything. Leave all tunnels connected.

1. Call `app_version` to see the running version and any verified update already staged locally. Call `app_check_update` to verify the latest stable manifest on demand. A failed check is reported separately from an up-to-date installation.
2. If `can_update` is true, review the version. After you agree, the assistant can call `app_update` with that exact `version` and `confirm: true`. Approve the separate prompt on the computer running TN-LX. Declining, timing out or failing verification leaves the running version in place.
3. When `restart_required` is true, reconnect the TN-LX MCP server in your client and call `app_version` again. The verified program is shared with the portable desktop launcher for this OS account. Running sessions keep their current code until restarted. No tunnel restart or catalog import is required.

**Permissions** · An enabled profile can check versions. The update request is available by default with effective **Manage** access. To allow application updates without granting tunnel or configuration changes, set `TNLX_MCP_APP_UPDATES` to `"1"` in the TN-LX server environment in your MCP client. Set it to `"0"` to prevent MCP update requests even with **Manage**. Reconnect after changing the environment. This option cannot enable a disabled profile or bypass local confirmation. The offline and original modes below disable online checks and downloads. Source installations can check versions manually and use their normal installation method to upgrade.

**First upgrade from 1.6.0 or earlier** · Older MCP servers do not have these tools. Once 1.6.1 or later is available on the stable channel, start your existing portable launcher once with `--sem-navegador` from the extracted folder. For the English launchers use `& ".\Start Windows.cmd" --sem-navegador` in PowerShell or `./Start\ Mac.command --sem-navegador` in a macOS terminal. Use the actual launcher name if it differs. After startup, stop that temporary local server with Ctrl+C and reconnect MCP. Keep the private session address out of chat and logs.

<details>
<summary><strong>Offline operation and recovery</strong></summary>

If GitHub is unavailable, the launcher uses the latest valid local version it can select. Set `TNLX_UPDATES=offline` before launch to skip the online check. Set `TNLX_UPDATES=original` to run the version bundled in the ZIP. Remove the variable to resume normal updates.

</details>

## Enterprise security

### What the controls protect

| Boundary | Control | Operational responsibility |
| --- | --- | --- |
| Assistant and local account | MCP filters information by environment and requests local approval for changes. A machine policy can lower access. | Give the client only the tools it needs. A client with independent shell or file access can act outside MCP. Restrict server access with SSH and network policy. |
| Profile and system vault | Optional vault references replace saved sync and webhook URLs. OpenSSH handles SSH keys separately. | Restrict profile and catalog file permissions. Hostnames, file paths and catalog contents remain local files. Software running as the same user may access that user's vault. |
| Browser and local service | The portable app uses a private session. The optional CLI Web UI serves bundled scripts and styles under a restrictive content policy. | Keep session links private. Use the legacy Web UI only on a trusted workstation. Local processes can reach its loopback API. |
| Publisher and workstation | The launcher checks the signed manifest and archive digest. Private catalogs have a separate signing identity. | Verify the first download and catalog fingerprint independently. Keep signing keys separate from application files and cloud sync. |

### Enforce MCP limits on managed computers

Deploy an administrator-owned UTF-8 JSON file, readable by users and writable only by administrators. Protect its parent directory as well. Use atomic replacement when updating policy. On Unix both must be owned by root with no group or world write access. On Windows enforce this using system ACLs.

| Platform | Policy location |
| --- | --- |
| Windows | `%SystemRoot%\TN-LX\policy.json` |
| macOS | `/Library/Application Support/TN-LX/policy.json` |
| Linux | `/etc/tnlx/policy.json` |

```json
{
  "mcp_max": {
    "*": "diagnostic",
    "LAB": "operate",
    "PROD": "off"
  },
  "mcp_updates": false
}
```

The example caps LAB at **Operate**, hides production and limits other groups to diagnostics. A profile that grants LAB read access stays read-only. The accepted values in increasing order are `off`, `diagnostic`, `read`, `operate` and `manage`. Names are case insensitive. STG/TST, PRE/PP and PROD/PRD share the stricter explicit ceiling of each pair. The wildcard is the fallback for other names. For an allowlist, use `"*" : "off"` and list exceptions.

**Management** · **MCP permissions** shows the organization limit alongside the saved preference. Client restrictions and local approvals still apply. The server checks permissions again on each operation. Reconnect after changes to refresh the advertised tools. Setting `mcp_updates` to `false` blocks assistant requests to install updates, while version checks and Desktop updates remain available.

Without this file, existing settings continue to apply. An unreadable or malformed file, an unknown field, duplicate keys or invalid values disable MCP tools and reject signed portable updates until repaired. The profile remains unchanged. This control assumes a trusted installation. Deploy and monitor the policy with your device management system, since removing it restores the default behavior.

### Protect saved URLs

1. On Windows or macOS, open **Management**, choose SSH settings, then expand **Startup and refresh settings**.
2. Select **Protect saved URLs in the system keychain**, review the changes and confirm. CLI users can run `tnlx protect --json` on their default profile.
3. Test the next sync with a trusted source. If the vault is locked or unavailable, unlock it or replace the address on that computer.

The operation is opt-in. TN-LX writes and checks the vault entries before replacing URLs in the profile and its immediate backup. It does not import SSH private keys or passphrases. Existing plaintext profiles remain usable. Copies already exported or synced may still contain secrets. Rotate any URL that has been exposed.

Vault references belong to the operating system account. Re-enter the URLs when moving a protected profile to a new account or machine. Upgrade all clients that share the profile before enabling protection. Older versions do not resolve vault references. Retired entries can remain in the vault to support recovery from backups.

### Local audit events

TN-LX records selected tunnel starts and stops, catalog and profile commits, MCP change requests and update staging in `events.jsonl`. Each entry contains UTC time, event, outcome and process ID. The event schema excludes arguments, service names, addresses, paths, credentials and error messages. The file rotates at 1 MiB and retains one previous file.

| System | Folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\tnlx-programa\audit` |
| macOS | `~/Library/Logs/TN-LX` |
| Linux | `$XDG_STATE_HOME/tnlx/audit` or `~/.local/state/tnlx/audit` |

These local records are best effort and can be modified by the account owner. A full disk does not interrupt tunnel operations. Use a managed collector and protected storage if you need centralized retention or independent evidence.

### Rotate or revoke release keys

1. Distribute a verified 1.7.0 or newer **launcher** to all managed computers. An older ZIP continues to use its original bootstrap even after an automatic application update.
2. Verify the replacement Ed25519 public key through an independent channel. Add `release_keys` to the machine policy on the signing workstation and clients. Supply one to eight public keys as lowercase 64-character hexadecimal strings. This list **replaces** the built-in key. For planned rotation include the old and new public keys during the transition.
3. Verify a release signed with the replacement key on a pilot computer. Then remove the retired public key. TN-LX rechecks cached releases against the current list.
4. If compromise is suspected, remove the affected key immediately. Use a known-good installer delivered through a trusted channel, replace any affected launcher and restart clients. Review already running software separately. Revocation does not terminate running processes.

Catalog trust stays separate. For a new catalog publisher, verify the new fingerprint out of band before subscribing again.

### Report a security issue

Use **Security** · **Report a vulnerability** on GitHub if available, or contact the maintainer privately through an established channel. Include the version, platform, impact and a minimal example with synthetic data. Keep credentials, private catalogs, internal hostnames and session URLs out of public issues.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| **Conflict** | Run `tnlx which 15432` with the affected port, then select **Resolve** and review the proposed alternative. |
| **External** | Manage the connection from the application that started it. |
| Authentication rejected | Confirm the username, SSH key, public key registration and agent status. |
| Unknown or changed server key | Confirm the bastion fingerprint with its owner before connecting again. |
| **Active** but the service does not respond | Use **Test TCP port** in service details. Check the service protocol and credentials separately. |
| Invalid browser session | Reopen the launcher and use the new tab. Each session has a private address. |
| MCP and the dashboard show different services | Check the profile, startup CSV, environment permissions and client limits. Reconnect the client. |
| No OneDrive catalog found | Confirm local sync, then use **Choose folder** to select the folder containing `catalogo.tnlx`. |

## Development

Use Python 3.10 or later, Node.js 22.13 or later, npm and OpenSSH. Some local dialogs require Tk. On Linux, install the Tk bindings for your Python version. Run the following from the repository root.

<details>
<summary><strong>Create a virtual environment and build the portable app</strong></summary>

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS or Linux**

```sh
python3 -m venv .venv
. .venv/bin/activate
```

**All platforms, with the environment active**

```sh
python -m pip install -e ".[mcp,dev,web]" httpx
npm --prefix desktop ci
npm --prefix desktop run build
python desktop/build_local.py
python desktop/dist/tnlx-local.pyz
```

Use `python desktop/build_local.py --wheel` to build an installable Python package. If you already have the portable archive, install `psutil` and `cryptography` in your environment and run `python tnlx-local.pyz`. Install the MCP extra for assistant support.

</details>

<details>
<summary><strong>Run tests and build the native desktop</strong></summary>

```sh
python -m pytest -q
npm --prefix desktop test -- --run
```

For the native app, install Rust and the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/). Keep the virtual environment active.

```sh
python -m pip install -e ".[build]"
npm --prefix desktop run engine
npm --prefix desktop run tauri build
```

</details>

<details>
<summary><strong>Verify dependencies and sign native packages</strong></summary>

The [Desktop workflow](.github/workflows/desktop.yml) checks dependencies weekly, on changes to develop and on manual runs. It verifies the bundled legacy Web assets, produces CycloneDX dependency inventories for npm, Python and Rust and tests Windows and macOS compatibility. The inventory describes the resolved CI environment. Keep the final build inventory alongside your release records. Regenerate the Web assets with `npm --prefix desktop run build:web`. The legacy `/api/docs` endpoint serves the OpenAPI schema locally.

Use a dedicated signing workstation with the native prerequisites above. Run `python desktop/build_signed.py` from the repository root. This is separate from the portable update signature. The command rebuilds the helper and places verified output under `desktop/dist/signed`. Ordinary development builds do not invoke this signing process.

* **Windows** · Install a code signing certificate in the current user's certificate store. Make the Windows SDK SignTool available on PATH and set `TNLX_CERT_THUMBPRINT` to its 40-character thumbprint. The build checks the timestamp, certificate identity and signature of the helper, executable and NSIS installer.
* **macOS** · Install a Developer ID Application identity and configure a notarytool keychain profile. Set `APPLE_SIGNING_IDENTITY` to the full identity and `TNLX_NOTARY_PROFILE` to the profile name. The build submits the app and disk image to Apple, staples tickets and verifies the results. Only run this command when authorized to submit these artifacts.

Before rollout, test a clean download on each supported platform with a standard account and verify the publisher. Keep production credentials off pull request runners.

</details>

<details>
<summary><strong>Publish a signed portable update</strong></summary>

Align the Python, desktop and Tauri versions. Run the tests and build the React interface. Run `python desktop/build_local.py --sign` with the Base64 Ed25519 seed supplied through protected standard input. Keep the signing key outside the source tree.

Publish `tnlx-local.pyz` and `tnlx.sig` together under the matching stable tag, such as `v1.7.0`. Attach both portable ZIPs for new installations. Verify that every package excludes personal profiles, private catalogs and credentials.

</details>

---

Maintained by [João Silva](https://github.com/joaomarcosjmos) · [MIT license](LICENSE) · [Report an issue](https://github.com/joaomarcosjmos/tnlx/issues)

Include your OS, TN-LX version and steps to reproduce the problem. Remove connection details, local paths, session URLs and credentials before posting.
