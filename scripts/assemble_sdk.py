#!/usr/bin/env python3
import argparse
import gzip
import hashlib
from pathlib import Path
import shutil
import tarfile
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from inputs import Release, package_name, release
from sdk_feed import read_indexes, sha256
from sdk_runtime import repository_host

XSI = "http://www.w3.org/2001/XMLSchema-instance"
GENERIC = "http://schemas.android.com/repository/android/generic/02"


def write_indexes(
    feed: Path,
    lock: Release,
    *,
    assets: Path | None = None,
    urls: dict[str, str] | None = None,
) -> None:
    ET.register_namespace("xsi", XSI)
    host_os, host_arch = repository_host(lock["host"])
    scripts = lock["components"].get("aosstudio")
    for schema in (3, 4):
        namespace = (
            f"http://schemas.android.com/sdk/android/repo/repository2/{schema:02}"
        )
        ET.register_namespace("s", namespace)
        root = ET.Element(f"{{{namespace}}}sdk-repository", {"xmlns:g": GENERIC})
        for entry in lock["components"].values():
            if "package" not in entry:
                continue
            package = entry["package"]
            remote = ET.SubElement(root, "remotePackage", {"path": package})
            type_name = (
                "s:platformDetailsType"
                if package.startswith("platforms;")
                else "g:genericDetailsType"
            )
            details = ET.SubElement(
                remote, "type-details", {f"{{{XSI}}}type": type_name}
            )
            if package.startswith("platforms;"):
                version = lock["platform"]
                ET.SubElement(details, "api-level").text = str(version["api_level"])
                ET.SubElement(details, "extension-level").text = str(
                    version["extension_level"]
                )
                ET.SubElement(details, "base-extension").text = "true"
                ET.SubElement(
                    details, "layoutlib", {"api": str(version["layoutlib_api"])}
                )
            revision = ET.SubElement(remote, "revision")
            for key, number in zip(("major", "minor", "micro"), entry["revision"]):
                ET.SubElement(revision, key).text = str(number)
            ET.SubElement(remote, "display-name").text = {
                "emulator": "AOSStudio Emulator",
                "aosstudio": "AOSStudio Gradle integration",
            }.get(package, package)
            if package.startswith("agp;") and scripts:
                deps = ET.SubElement(remote, "dependencies")
                dependency = ET.SubElement(deps, "dependency", path="aosstudio")
                minimum = ET.SubElement(dependency, "min-revision")
                ET.SubElement(minimum, "major").text = str(scripts["revision"][0])
            archive = ET.SubElement(ET.SubElement(remote, "archives"), "archive")
            complete = ET.SubElement(archive, "complete")
            asset = (feed if package == "aosstudio" else assets or feed) / entry["name"]
            ET.SubElement(complete, "size").text = str(asset.stat().st_size)
            with asset.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha1").hexdigest()
            ET.SubElement(complete, "checksum", {"type": "sha1"}).text = digest
            ET.SubElement(complete, "url").text = (
                asset.name if urls is None else urls[asset.name]
            )
            if package != "aosstudio" and not package.startswith(
                ("platforms;", "agp;")
            ):
                ET.SubElement(archive, "host-os").text = host_os
                # SDK Manager reports the physical ARM CPU under Rosetta.
                # The installer enforces the Intel target via the archive filename.
                if lock["host"] != "x86_64-macos":
                    ET.SubElement(archive, "host-arch").text = host_arch
        ET.indent(root)
        (feed / f"repository2-{schema}.xml").write_bytes(
            ET.tostring(root, encoding="utf-8", xml_declaration=True)
        )


def pack_file(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = info.mtime = 0
    info.uname = info.gname = ""
    info.mode = 0o755 if info.isdir() else 0o644
    return info


def assemble(inputs: Path, output: Path) -> Path:
    lock = release()
    output.mkdir(parents=True, exist_ok=True)
    name = package_name(lock)
    with TemporaryDirectory(prefix=".assemble-", dir=output) as temporary:
        stage = Path(temporary)
        feed = stage / "feed"
        feed.mkdir()
        for entry in lock["components"].values():
            if "package" in entry:
                asset = feed / entry["name"]
                shutil.copyfile(inputs / entry["name"], asset)
                if sha256(asset) != entry["sha256"]:
                    raise ValueError(f"SHA-256 mismatch for {asset.name}")
        write_indexes(feed, lock)
        read_indexes(feed, lock["default_packages"], host=lock["host"])

        archive_path = stage / name
        with (
            archive_path.open("wb") as stream,
            gzip.GzipFile(
                filename="", mode="wb", fileobj=stream, mtime=0, compresslevel=1
            ) as compressed,
            tarfile.open(fileobj=compressed, mode="w|") as archive,
        ):
            archive.add(feed, arcname="feed", filter=pack_file)
        return archive_path.replace(output / name)


def main() -> None:
    parser = argparse.ArgumentParser(description="Assemble the SDK feed bundle.")
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    print(assemble(args.inputs, args.out))


if __name__ == "__main__":
    main()
