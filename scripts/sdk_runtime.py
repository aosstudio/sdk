import os
from pathlib import Path

ROOTFS_JAVA_HOME = "/usr/lib/jvm/java-21-openjdk-amd64"
HOST_ARCHES = {"x86_64": "x64", "aarch64": "aarch64"}


def host_triplet() -> str:
    host = os.uname()
    if host.sysname != "Linux" or host.machine not in HOST_ARCHES:
        raise ValueError(f"Unsupported SDK host: {host.sysname} {host.machine}")
    try:
        libc = "gnu" if os.confstr("CS_GNU_LIBC_VERSION") else "musl"
    except OSError:
        # musl reports EINVAL for the glibc-specific confstr name.
        libc = "musl"
    return f"{host.machine}-linux-{libc}"


def sandbox(runtime: Path | None, jdk: Path | None) -> tuple[list[str], str]:
    command = [
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
    ]
    if runtime is not None:
        command.extend(["--ro-bind", str(runtime), "/"])
        java_home = ROOTFS_JAVA_HOME
    else:
        if jdk is None:
            raise ValueError("Specify --jdk or --runtime")
        command.extend(["--ro-bind", "/usr", "/usr"])
        for name in ("/bin", "/sbin", "/lib", "/lib64"):
            if Path(name).is_symlink():
                command.extend(["--symlink", str(Path(name).readlink()), name])
            elif Path(name).is_dir():
                command.extend(["--ro-bind", name, name])
        command.extend(["--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache"])
        java_home = "/mnt/jdk"
    command.extend(["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/mnt"])
    if runtime is None:
        command.extend(["--ro-bind", str(jdk), java_home])
    return command, java_home
