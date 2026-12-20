#!/usr/bin/env python3
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from typing import TypedDict
from zipfile import ZipFile

from build_common.fetch import fetch_verified, sha256_file

from sdk_feed import rename_directory
from sdk_runtime import host_triplet

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "locks/release.json"
VERIFICATION = ROOT / "locks/verification.json"


class Download(TypedDict):
    url: str
    sha256: str


class Component(Download, total=False):
    name: str
    size: int
    package: str
    revision: list[int]


class Platform(TypedDict):
    api_level: int
    extension_level: int
    layoutlib_api: int


class Release(TypedDict):
    series: str
    default_packages: list[str]
    platform: Platform
    components: dict[str, Component]
    host: str
    hosts: dict[str, dict[str, str]]


def release() -> Release:
    result: Release = json.loads(RELEASE.read_text(encoding="utf-8"))
    host = os.environ.get("SDK_HOST") or host_triplet()
    if host not in result["hosts"]:
        raise ValueError(f"Unsupported SDK target: {host}")
    components = result["components"]
    for role, digest in result["hosts"][host].items():
        entry = components[role]
        name = entry["name"].replace("x86_64-linux-gnu", host)
        components[role] = {
            **entry,
            "name": name,
            "url": entry["url"].rsplit("/", 1)[0] + "/" + name,
            "sha256": digest,
        }
    result["host"] = host
    return result


def package_name(lock: Release) -> str:
    return f"aosstudio-sdk-{lock['series']}-{lock['host']}.tar.gz"


def fetch_all(downloads: list[tuple[Path, Download]]) -> None:
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = [
            pool.submit(fetch_verified, path, entry["url"], entry["sha256"])
            for path, entry in downloads
        ]
        for job in jobs:
            job.result()


def unpack(input_file: Path, destination: Path, inner: str = ".") -> None:
    digest = sha256_file(input_file)
    receipt = destination / ".archive-sha256"
    if destination.is_symlink() or (destination.exists() and not receipt.is_file()):
        raise FileExistsError(f"Expected a managed extracted input at {destination}")
    replace = receipt.is_file()
    if replace and receipt.read_text().strip() == digest:
        return
    with TemporaryDirectory(prefix=".unpack-", dir=destination.parent) as temporary:
        work = Path(temporary)
        if input_file.name.endswith(".tar.gz"):
            with tarfile.open(input_file) as archive:
                archive.extractall(work, filter="data")
        else:
            with ZipFile(input_file) as archive:
                archive.extractall(work)
                for member in archive.infolist():
                    mode = (member.external_attr >> 16) & 0o777
                    if mode and not member.is_dir():
                        (work / member.filename).chmod(mode)
        tree = work / inner
        (tree / receipt.name).write_text(digest + "\n")
        rename_directory(tree, destination, exchange=replace)


def prepare(directory: Path, *, packages_only: bool) -> None:
    components = release()["components"]
    files = {role: directory / entry["name"] for role, entry in components.items()}
    fetch_all(
        [
            (files[role], entry)
            for role, entry in components.items()
            if not packages_only or "package" in entry
        ]
    )
    if packages_only:
        return
    records: dict[str, Download] = json.loads(VERIFICATION.read_text())
    maven = directory / "maven"
    maven.mkdir(exist_ok=True)
    fetch_all(
        [(maven / "dependencies" / name, record) for name, record in records.items()]
    )
    unpack(files["jdk"], directory / "jdk")
    unpack(files["agp"], maven / "agp", f"{files['agp'].stem}/maven")
    unpack(files["gradle"], directory / "gradle", "gradle-9.6.0")
    unpack(files["cmdline-tools"], directory / "manager", "cmdline-tools")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch the locked SDK and verification inputs."
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--package-name", action="store_true")
    parser.add_argument("--packages-only", action="store_true")
    args = parser.parse_args()
    if args.package_name:
        print(package_name(release()))
    else:
        prepare(args.out, packages_only=args.packages_only)


if __name__ == "__main__":
    main()
