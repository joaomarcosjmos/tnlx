"""Processo SSH e estado do port-forward."""

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Optional


def _windows_key_permission_hint(stderr: str, identity_path: Optional[Path]) -> str:
    """Anexa comandos icacls quando o OpenSSH do Windows recusa a chave por ACL."""
    if os.name != "nt":
        return ""
    low = (stderr or "").lower()
    if "bad permissions" not in low and "unprotected private key" not in low:
        return ""
    path = identity_path
    if path is None:
        m = re.search(r'Load key "([^"]+)"', stderr)
        if m:
            path = Path(m.group(1))
        else:
            m = re.search(r"Permissions for ['\"]([^'\"]+)['\"]", stderr)
            if m:
                path = Path(m.group(1))
    if path is None:
        return (
            "\n\n[Windows] A chave foi recusada por permissões demasiado abertas. "
            "Restrinja a ACL só ao teu utilizador (icacls como abaixo, com o caminho real)."
        )
    try:
        ac = str(path.resolve()).replace("/", "\\")
    except OSError:
        ac = str(path).replace("/", "\\")
    return (
        "\n\n[Windows] O ssh recusa a chave enquanto «Users» / «BUILTIN\\Users» "
        "tiverem acesso. Na ordem (cmd; se «Acesso negado», cmd como Administrador):\n"
        f'  icacls "{ac}" /inheritance:r\n'
        f'  icacls "{ac}" /remove:g "Users"\n'
        f'  icacls "{ac}" /remove:g "Authenticated Users"\n'
        f'  icacls "{ac}" /remove:g "BUILTIN\\Users"\n'
        f'  icacls "{ac}" /remove:g "*S-1-5-32-545"\n'
        f'  icacls "{ac}" /remove:g "*S-1-5-11"\n'
        f'  icacls "{ac}" /grant:r "%USERNAME%:R"\n'
        "S-1-5-32-545 = BUILTIN\\Users (como no erro do ssh). Linhas /remove: ignore "
        "«não processado» se já não existir.\n"
        "Ou, na raiz do repo tnlx: powershell -ExecutionPolicy Bypass -File "
        f'.\\scripts\\fix_ssh_key_acl.ps1 -KeyPath "{ac}"'
    )


class Tunnel:
    def __init__(
        self,
        group: str,
        service: str,
        local_port: str,
        remote_ip: str,
        remote_port: str,
        ssh_host: str,
        ssh_identity_file: Optional[str] = None,
        ssh_agent: bool = False,
    ):
        self.group = group
        self.service = service
        self.local_port = local_port
        self.remote_ip = remote_ip
        self.remote_port = remote_port
        self.ssh_host = ssh_host
        self.ssh_identity_file = ssh_identity_file
        self.ssh_agent = ssh_agent is True
        self.process: Optional[subprocess.Popen] = None
        self._last_stderr: str = ""
        # Quando True, o processo terminou por stop() explícito (GUI); não reconectar.
        self._user_requested_stop: bool = False

    def start(self) -> tuple[bool, str]:
        """
        Inicia o túnel via SSH port-forwarding (attached — usado pela GUI).
        Retorna (ok: bool, mensagem_de_erro: str). Aguarda 0.8s para
        detectar falhas imediatas (refused/timeout).

        A política de autenticação é partilhada com start_detached.
        """
        self._user_requested_stop = False
        cmd, identity_key_path = self._build_ssh_cmd()
        try:
            self.process = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=self._clean_env(),
            )

            time.sleep(0.8)
            if self.process.poll() is not None:
                try:
                    _, err = self.process.communicate(timeout=1)
                except (subprocess.TimeoutExpired, OSError, ValueError):
                    err = ""
                raw = err.strip() or f"ssh finalizou com código {self.process.returncode}"
                msg = raw + _windows_key_permission_hint(raw, identity_key_path)
                self.process = None
                return False, msg

            return True, ""

        except Exception as e:
            self.process = None
            return False, str(e)

    def _build_ssh_cmd(self) -> tuple[list[str], Optional[Path]]:
        """Construct the ssh command line for this tunnel.

        Returns (argv, identity_key_path_if_any). Used by both the attached
        start() flow and the detached start_detached() flow used by `tnlx up`.

        Agent access is opt-in. An explicit identity limits agent key selection.
        """
        cmd: list[str] = ["ssh"]
        identity_key_path: Optional[Path] = None
        if self.ssh_identity_file:
            key_path = Path(self.ssh_identity_file).expanduser()
            if key_path.is_file():
                cmd.extend(["-i", str(key_path)])
                identity_key_path = key_path
        if not self.ssh_agent:
            cmd.extend(["-o", "IdentityAgent=none"])
        if not self.ssh_agent or self.ssh_identity_file:
            cmd.extend(["-o", "IdentitiesOnly=yes"])
        cmd.extend(
            [
                "-N",
                "-o", "BatchMode=yes",
                # ConnectTimeout bounds a hung connect (VPN/bastion down);
                # ExitOnForwardFailure makes ssh exit instead of lingering
                # with a dead forward when the local bind fails (port taken),
                # so `up` reports the truth rather than a false "started".
                "-o", "ConnectTimeout=8",
                "-o", "ExitOnForwardFailure=yes",
                "-o", "ServerAliveInterval=30",
                "-o", "ServerAliveCountMax=3",
                "-o", "ForwardAgent=no",
                "-L", f"{self.local_port}:{self.remote_ip}:{self.remote_port}",
                # `--` terminates option parsing so an ssh_host that starts
                # with '-' can never be interpreted as an ssh option.
                "--",
                self.ssh_host,
            ]
        )
        return cmd, identity_key_path

    def _clean_env(self) -> dict:
        env = os.environ.copy()
        if self.ssh_agent:
            return env
        for key in (
            "SSH_AUTH_SOCK",
            "SSH_AGENT_PID",
            # 1Password on Windows publishes this; remove for good measure.
            "_1PASSWORD_SSH_AGENT",
        ):
            env.pop(key, None)
        return env

    def start_detached(self) -> tuple[bool, str, Optional[int]]:
        """Spawn ssh detached from the parent so the tunnel outlives the CLI.

        Used by `tnlx up`. Returns (ok, error_message, pid_or_None). Waits
        0.8s to catch immediate failures (connection refused, key rejected).
        """
        cmd, identity_key_path = self._build_ssh_cmd()
        if os.name == "nt":
            popen_kwargs = {
                "creationflags": (
                    subprocess.DETACHED_PROCESS
                    | subprocess.CREATE_NEW_PROCESS_GROUP
                ),
            }
        else:
            popen_kwargs = {"start_new_session": True}
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=self._clean_env(),
                **popen_kwargs,
            )
            time.sleep(0.8)
            if proc.poll() is not None:
                try:
                    _, err_bytes = proc.communicate(timeout=1)
                except (subprocess.TimeoutExpired, OSError, ValueError):
                    err_bytes = b""
                raw = (err_bytes or b"").decode("utf-8", errors="replace").strip()
                msg = (
                    raw
                    or f"ssh exited with code {proc.returncode}"
                ) + _windows_key_permission_hint(raw, identity_key_path)
                return False, msg, None
            # Detach stderr — close pipe so we don't keep a parent-side handle.
            try:
                if proc.stderr is not None:
                    proc.stderr.close()
            except Exception:
                pass
            return True, "", proc.pid
        except Exception as e:
            return False, str(e), None

    def stop(self):
        self._user_requested_stop = True
        if self.process:
            try:
                self.process.terminate()
                self.process.wait(timeout=3)
            except (subprocess.TimeoutExpired, OSError):
                pass
            finally:
                self.process = None

    def sync_state(self) -> bool:
        """
        Se o processo ssh já terminou (VPN, rede, etc.), libera o estado.
        Retorna True se havia processo e ele acabou nesta chamada.
        """
        if self.process is None:
            return False
        if self.process.poll() is None:
            return False
        self._last_stderr = ""
        try:
            _, err = self.process.communicate(timeout=2)
            self._last_stderr = (err or "").strip()
        except (subprocess.TimeoutExpired, OSError, ValueError):
            pass
        self.process = None
        return True

    @property
    def is_running(self) -> bool:
        self.sync_state()
        return self.process is not None

    def __repr__(self):
        return (
            f"{self.group}/{self.service}: "
            f"localhost:{self.local_port} -> {self.remote_ip}:{self.remote_port}"
        )
