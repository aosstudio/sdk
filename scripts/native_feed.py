"""Prepare SDK Manager indexes from local archives or tagged releases."""

import argparse
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZipInfo

from assemble_sdk import XSI, write_indexes
from inputs import Component, fetch_all, release
from sdk_feed import ADDONS_LIST, read_indexes, sha256

HOST_PACKAGE = re.compile(
    r"aosstudio-(agp|build-tools|cmake|ndk|emulator)-(\d+\.\d+\.\d+)-(.+)\.zip"
)


def coordinates(name: str, host: str) -> tuple[str, str] | None:
    if platform := re.fullmatch(r"aosstudio-sdk-platform-(\d+(?:\.\d+)?)\.zip", name):
        return "sdk-platform", platform[1]
    match = HOST_PACKAGE.fullmatch(name)
    if not match or match[3] != ("maven" if match[1] == "agp" else host):
        return None
    return match[1], match[2]


def component_package(path: Path, host: str) -> Component:
    package = coordinates(path.name, host)
    if not package:
        raise ValueError(f"Unsupported SDK archive for {host}: {path.name}")
    tool, version = package
    if tool == "sdk-platform":
        return Component(
            name=path.name,
            url=path.resolve().as_uri(),
            package=f"platforms;android-{version}",
            sha256=sha256(path),
        )
    if tool == "agp":
        root = f"{path.stem}/"
    elif tool in ("emulator", "build-tools"):
        root = f"{tool}/"
    else:
        root = f"{tool}-{version}/"
    with ZipFile(path) as archive:
        metadata = archive.read(root + "source.properties").decode()
        if re.findall(r"^Pkg\.Revision\s*=\s*(\S+)", metadata, re.M) != [version]:
            raise ValueError(f"Incorrect revision in {path.name}")
        if tool == "agp":
            maven = root + "maven/com/android/"
            required = [
                root + "LICENSE",
                maven + f"application/com.android.application.gradle.plugin/{version}/"
                f"com.android.application.gradle.plugin-{version}.pom",
            ]
            for module in ("gradle", "builder"):
                stem = maven + f"tools/build/{module}/{version}/{module}-{version}"
                required.extend(stem + suffix for suffix in (".jar", ".pom", ".module"))
            for name in required:
                if not archive.getinfo(name).file_size:
                    raise ValueError(f"Empty entry in {path.name}: {name}")
        elif tool in ("cmake", "emulator", "build-tools"):
            exe = ".exe" if host.endswith("-windows") else ""
            if tool == "build-tools":
                programs = ["aapt2", "aidl", "zipalign"]
            elif tool == "emulator":
                paths = re.findall(r"^Pkg\.Path\s*=\s*(\S+)", metadata, re.M)
                if paths != ["emulator"]:
                    raise ValueError(f"Incorrect package path in {path.name}")
                arch, system, *_ = host.split("-")
                if system == "macos":
                    system = "darwin"
                programs = [
                    "emulator",
                    "qemu-img",
                    f"qemu/{system}-{arch}/qemu-system-aarch64-headless",
                ]
            else:
                programs = ["bin/cmake", "bin/ctest", "bin/ninja"]
                share = root + "share/cmake-" + version.rsplit(".", 1)[0]
                archive.getinfo(f"{share}/Modules/CMake.cmake")
            for name in programs:
                info = archive.getinfo(f"{root}{name}{exe}")
                if not info.file_size or (
                    not exe and not (info.external_attr >> 16) & 0o111
                ):
                    raise ValueError(f"Missing executable in {path.name}: {name}")
        else:
            archive.getinfo(root + "build/cmake/android.toolchain.cmake")
    return Component(
        name=path.name,
        url=path.resolve().as_uri(),
        package="emulator" if tool == "emulator" else f"{tool};{version}",
        revision=list(map(int, version.split("."))),
        sha256=sha256(path),
    )


def add_gradle_scripts(output: Path, components: dict[str, Component]) -> None:
    if not any(
        entry.get("package", "").startswith("agp;") for entry in components.values()
    ):
        return
    root = Path(__file__).resolve().parents[1]
    revision = 1
    asset = output / f"aosstudio-gradle-{revision}.zip"
    with ZipFile(asset, "w") as archive:
        for name in ("agp.init.gradle", "env.sh", "env.cmd", "env.ps1", "LICENSE"):
            path = root / name if name == "LICENSE" else root / "aosstudio" / name
            info = ZipInfo(f"aosstudio/{name}")
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    components["aosstudio"] = Component(
        name=asset.name,
        package="aosstudio",
        revision=[revision],
        url=f"https://github.com/aosstudio/sdk/releases/download/latest/{asset.name}",
        size=asset.stat().st_size,
        sha256=sha256(asset),
    )


def local_feed(output: Path, archives: list[Path]) -> None:
    lock = release()
    components = lock["components"]
    components.clear()
    for archive in archives:
        entry = component_package(archive, lock["host"])
        package = entry["package"]
        if package in components:
            raise ValueError(f"Duplicate SDK package: {package}")
        components[package] = entry
        target = output / entry["name"]
        shutil.copyfile(archive, target)
        if sha256(target) != entry["sha256"]:
            raise ValueError(f"Archive changed during staging: {archive}")
    add_gradle_scripts(output, components)
    write_indexes(output, lock)
    read_indexes(output, list(components), host=lock["host"])


def write_addons(output: Path, host: str) -> None:
    abi = {"x86_64": "x86_64", "aarch64": "arm64-v8a"}[host.split("-")[0]]
    ET.register_namespace("xsi", XSI)
    namespace = "http://schemas.android.com/sdk/android/addons-list/7"
    ET.register_namespace("a", namespace)
    addons = ET.Element(f"{{{namespace}}}sdk-addons-list")
    site = ET.SubElement(
        addons,
        "site",
        {f"{{{XSI}}}type": "a:sysImgSiteType"},
    )
    ET.SubElement(
        site, "url"
    ).text = f"https://github.com/aosstudio/avd/releases/download/latest/sys-img2-5-{abi}.xml"
    ET.SubElement(site, "displayName").text = "AOSStudio system images"
    ET.indent(addons)
    ET.ElementTree(addons).write(
        output / ADDONS_LIST, encoding="utf-8", xml_declaration=True
    )


def catalog(output: Path, releases: Path, cache: Path) -> None:
    """Select the newest tagged build of each supported package for one host."""
    lock = release()
    components = lock["components"]
    base = {role: entry for role, entry in components.items() if "package" in entry}
    fixed = ("cmdline-tools", "platform-tools")
    candidates: dict[str, tuple[tuple[int, ...], Component]] = {}
    for repo in (*base, "ndk", "cmake", "agp", "emulator"):
        records = (releases / f"{repo}.jsonl").read_bytes().splitlines()
        for item in map(json.loads, records):
            tag = item["tag_name"]
            version = re.fullmatch(r"v([0-9][A-Za-z0-9.+_-]*)-([1-9]\d*)", tag)
            if not version or item["draft"] or item["prerelease"]:
                continue
            for asset in item["assets"]:
                name = asset["name"]
                if repo in fixed:
                    if name != base[repo]["name"]:
                        continue
                else:
                    package = coordinates(name, lock["host"])
                    if not package or package[0] != repo:
                        continue
                    if package[1] != version[1]:
                        raise ValueError(f"Inconsistent package tag: {tag}/{name}")
                url = f"https://github.com/aosstudio/{repo}/releases/download/{tag}/{name}"
                digest = asset.get("digest") or ""
                size = asset.get("size")
                if (
                    asset["browser_download_url"] != url
                    or not re.fullmatch("sha256:[0-9a-f]{64}", digest)
                    or type(size) is not int
                    or size <= 0
                ):
                    raise ValueError(f"Invalid release asset: {name}")
                key = name
                priority: tuple[int, ...] = (int(version[2]),)
                if repo == "emulator":
                    # All Emulator versions install into the same SDK directory.
                    key = "emulator"
                    priority = (*map(int, version[1].split(".")), *priority)
                if key not in candidates or priority > candidates[key][0]:
                    candidates[key] = (
                        priority,
                        Component(name=name, url=url, sha256=digest[7:], size=size),
                    )
    if "emulator" not in candidates:
        raise ValueError(f"Missing tagged Emulator for {lock['host']}")
    selected = {entry["name"]: entry for _, entry in candidates.values()}
    for entry in base.values():
        name = entry["name"]
        if name not in selected or selected[name]["sha256"] != entry["sha256"]:
            raise ValueError(f"Missing tagged asset matching the SDK lock: {name}")
    fetch_all([(cache / name, entry) for name, entry in selected.items()])
    components.clear()
    for role in fixed:
        components[role] = base[role]
    for name in sorted(selected):
        if (cache / name).stat().st_size != selected[name]["size"]:
            raise ValueError(f"Release asset size mismatch: {name}")
        if coordinates(name, lock["host"]):
            entry = component_package(cache / name, lock["host"])
            components[entry["package"]] = entry
    add_gradle_scripts(output, components)
    if scripts := components.get("aosstudio"):
        selected[scripts["name"]] = scripts
    urls = {name: entry["url"] for name, entry in selected.items()}
    write_indexes(output, lock, assets=cache, urls=urls)
    write_addons(output, lock["host"])
    (output / "inventory.json").write_text(
        json.dumps(selected, indent=2, sort_keys=True) + "\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cache", type=Path, default=Path("out/catalog-inputs"))
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("--archives", type=Path, nargs="+")
    sources.add_argument("--releases", type=Path)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.exists():
        raise FileExistsError(f"Choose a new output directory: {args.out}")
    with TemporaryDirectory(dir=args.out.parent) as temporary:
        work = Path(temporary)
        if args.releases:
            catalog(work, args.releases, args.cache)
        else:
            local_feed(work, args.archives)
        work.rename(args.out)


if __name__ == "__main__":
    main()
