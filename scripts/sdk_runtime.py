import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from typing import BinaryIO

ROOTFS_JAVA_HOME = "/usr/lib/jvm/java-21-openjdk-amd64"
HOST_ARCHES = {"x86_64": "x64", "aarch64": "aarch64"}


def host_triplet() -> str:
    if sys.platform == "win32":
        machine = os.environ.get("PROCESSOR_ARCHITEW6432", platform.machine())
        arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(machine.lower())
        if arch is None:
            raise ValueError(f"Unsupported Windows SDK host: {machine}")
        return f"{arch}-windows"
    host = os.uname()
    if host.sysname == "Darwin" and host.machine in ("arm64", "x86_64"):
        arch = "aarch64" if host.machine == "arm64" else host.machine
        return f"{arch}-macos"
    if host.sysname != "Linux" or host.machine not in HOST_ARCHES:
        raise ValueError(f"Unsupported SDK host: {host.sysname} {host.machine}")
    try:
        libc = "gnu" if os.confstr("CS_GNU_LIBC_VERSION") else "musl"
    except OSError:
        # musl reports EINVAL for the glibc-specific confstr name.
        libc = "musl"
    return f"{host.machine}-linux-{libc}"


def repository_host(host: str) -> tuple[str, str]:
    arch, system, *_ = host.split("-")
    return ("macosx" if system == "macos" else system), HOST_ARCHES[arch]


class SdkRuntime:
    def __init__(self, runtime: Path | None, jdk: Path | None) -> None:
        self.mounts: dict[str, tuple[Path, bool]] = {}
        self.base: list[str] = []
        if sys.platform in ("darwin", "win32"):
            if runtime is not None or jdk is None:
                raise ValueError("Specify an extracted JDK with --jdk")
            self.java_home = self.bind(jdk, "/mnt/jdk")
            return

        self.base = [
            "bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
        ]
        if runtime is not None:
            self.base.extend(["--ro-bind", str(runtime), "/"])
            self.java_home = ROOTFS_JAVA_HOME
        else:
            if jdk is None:
                raise ValueError("Specify --jdk or --runtime")
            self.base.extend(["--ro-bind", "/usr", "/usr"])
            for name in ("/bin", "/sbin", "/lib", "/lib64"):
                if Path(name).is_symlink():
                    self.base.extend(["--symlink", str(Path(name).readlink()), name])
                elif Path(name).is_dir():
                    self.base.extend(["--ro-bind", name, name])
            self.base.extend(["--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache"])
            self.java_home = self.bind(jdk, "/mnt/jdk")
        self.base.extend(["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/mnt"])

    def bind(self, source: Path, target: str, *, writable: bool = False) -> str:
        self.mounts[target] = (source, writable)
        return str(source) if sys.platform in ("darwin", "win32") else target

    def run(
        self,
        args: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        allow_loopback: bool = False,
        stdout: BinaryIO | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[bytes]:
        stderr = subprocess.STDOUT if stdout is not None else None
        if sys.platform != "win32":
            command = self.command(
                args, cwd=cwd, env=env, allow_loopback=allow_loopback
            )
            return subprocess.run(command, stdout=stdout, stderr=stderr, check=check)

        system_root = Path(os.environ["SystemRoot"])
        shell = system_root / "System32/cmd.exe"
        environment = {
            **env,
            "OS": "Windows_NT",
            "SystemRoot": str(system_root),
            "ComSpec": str(shell),
            "SystemDrive": system_root.drive,
            "PATH": os.pathsep.join(
                (str(Path(self.java_home) / "bin"), str(shell.parent), str(system_root))
            ),
            "USERPROFILE": env["HOME"],
        }
        if temp := env.get("TMPDIR"):
            environment.update(TEMP=temp, TMP=temp)
        windows_command: list[str] | str = args
        if args[0].lower().endswith(".bat"):
            if any('"' in arg for arg in args):
                raise ValueError("Windows batch arguments cannot contain double quotes")
            # Expand each argument once inside quotes, including percent signs in paths.
            variables = {
                f"AOSSTUDIO_ARG_{index}": value for index, value in enumerate(args)
            }
            environment.update(variables)
            arguments = " ".join(f'"%{name}%"' for name in variables)
            windows_command = f'"{shell}" /d /v:off /s /c "{arguments}"'
        return subprocess.run(
            windows_command,
            cwd=cwd,
            env=environment,
            stdout=stdout,
            stderr=stderr,
            check=check,
        )

    def command(
        self,
        args: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        allow_loopback: bool = False,
    ) -> list[str]:
        if sys.platform == "darwin":
            read_only = (
                "/System",
                "/Library/Apple",
                "/usr",
                "/bin",
                "/sbin",
                "/dev",
                "/private/etc",
                "/private/var/db/timezone",
            )
            mounts = [(path.resolve(), write) for path, write in self.mounts.values()]
            readable = (*read_only, *(str(path) for path, _ in mounts))
            writable = [str(path) for path, write in mounts if write]
            # getcwd walks parent directories even when only a mounted tree is readable.
            ancestors = sorted(
                {str(parent) for path, _ in mounts for parent in path.parents}
            )
            profile = [
                "(version 1)",
                "(allow default)",
                "(deny network*)",
                "(deny file-read-data)",
                "(deny file-write*)",
                *(
                    f"(allow file-read-data (literal {json.dumps(path, ensure_ascii=False)}))"
                    for path in ancestors
                ),
                '(allow file-write-data (literal "/dev/null"))',
                *(
                    f"(allow file-read-data (subpath {json.dumps(path, ensure_ascii=False)}))"
                    for path in readable
                ),
                *(
                    f"(allow file-write* (subpath {json.dumps(path, ensure_ascii=False)}))"
                    for path in writable
                ),
            ]
            if allow_loopback:
                profile.extend(
                    [
                        '(allow network-bind network-inbound (local ip "localhost:*"))',
                        '(allow network-outbound (remote ip "localhost:*"))',
                    ]
                )
            return [
                "/bin/sh",
                "-c",
                'cd "$1" && shift && exec "$@"',
                "sdk-sandbox",
                cwd,
                "/usr/bin/env",
                "-i",
                *(f"{key}={value}" for key, value in env.items()),
                "/usr/bin/sandbox-exec",
                "-p",
                "\n".join(profile),
                *args,
            ]

        command = self.base.copy()
        for target, (source, writable_mount) in self.mounts.items():
            command.extend(
                ["--bind" if writable_mount else "--ro-bind", str(source), target]
            )
        command.extend(["--chdir", cwd])
        for key, value in env.items():
            command.extend(["--setenv", key, value])
        return [*command, "--", *args]
