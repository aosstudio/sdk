#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from inputs import RELEASE, release
from install_sdk import default_packages
from sdk_runtime import SdkRuntime
from sdk_feed import index_digests, sha256, stage_provider

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = [sys.executable, str(ROOT / "scripts/install_sdk.py")]
if sys.platform == "darwin":
    # Keep the interpreter slice when spawning the installer under Rosetta.
    INSTALLER[:0] = ["/usr/bin/arch", f"-{os.uname().machine}"]
CERT_DIGEST = re.compile(
    r"^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]{64})$", re.M
)


def run(
    command: list[str],
    log: Path,
    *,
    expected: int = 0,
    runtime: SdkRuntime | None = None,
    cwd: str = "",
    env: dict[str, str] | None = None,
    allow_loopback: bool = False,
) -> None:
    with log.open("xb") as stream:
        if runtime is None:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT)
        else:
            assert env is not None
            result = runtime.run(
                command, cwd=cwd, env=env, allow_loopback=allow_loopback, stdout=stream
            )
    if result.returncode != expected:
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 8192))
            print(
                stream.read().decode("utf-8", errors="replace").rstrip(),
                file=sys.stderr,
            )
        raise ValueError(
            f"Command returned {result.returncode}, expected {expected}. See {log}"
        )


def sample_apk(module: str) -> Path:
    return Path(f"{module}/build/outputs/apk/debug/{module}-debug.apk")


def build_samples(
    args: argparse.Namespace,
    sdk: Path,
    output: Path,
    gradle_cache: Path,
    repeats: int,
    debug_key: Path | None = None,
) -> dict[str, dict[str, str]]:
    (build_tools_package,) = (
        package for package in default_packages() if package.startswith("build-tools;")
    )
    target_sdk = release()["platform"]["api_level"]
    state = output / "state"
    (state / "home").mkdir(parents=True)
    (state / "tmp").mkdir()
    if debug_key is not None:
        key_dir = state / "home/.android"
        key_dir.mkdir()
        shutil.copy2(debug_key, key_dir / "debug.keystore")
    sandbox = SdkRuntime(args.runtime, args.jdk)
    inputs = sandbox.bind(args.inputs, "/mnt/inputs")
    gradle = sandbox.bind(args.gradle, "/mnt/gradle")
    cache = sandbox.bind(gradle_cache, "/mnt/cache", writable=True)
    sdk_root = sandbox.bind(sdk, "/mnt/sdk")
    state_root = sandbox.bind(state, "/mnt/state", writable=True)
    sandbox.bind(state / "tmp", "/tmp", writable=True)
    build_tools = f"{sdk_root}/{build_tools_package.replace(';', '/')}"
    windows = sys.platform == "win32"
    batch = ".bat" if windows else ""
    exe = ".exe" if windows else ""
    gradle_command = f"{gradle}/bin/gradle{batch}"
    aapt = f"{build_tools}/aapt{exe}"
    apksigner = f"{build_tools}/apksigner{batch}"
    home = f"{state_root}/home"
    temp = f"{state_root}/tmp"
    environment = {
        "JAVA_HOME": sandbox.java_home,
        "PATH": f"{sandbox.java_home}/bin:/usr/bin:/bin",
        "HOME": home,
        "ANDROID_USER_HOME": f"{home}/.android",
        "ANDROID_HOME": sdk_root,
        "AOSSTUDIO_MAVEN": inputs,
        "GRADLE_USER_HOME": cache,
        "LC_ALL": "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8",
        "TMPDIR": temp,
        "TZ": "UTC",
    }
    if args.native_libs:
        if sys.platform != "linux":
            raise ValueError("--native-libs requires Linux")
        environment["LD_LIBRARY_PATH"] = sandbox.bind(
            args.native_libs, "/mnt/native-libs"
        )
    if args.reference_sdk is not None:
        run(
            [gradle_command, "--version"],
            output / "gradle-version.log",
            runtime=sandbox,
            cwd=state_root,
            env=environment,
        )

    results: dict[str, dict[str, str]] = {}
    for mode, source, modules in (
        ("built-in", args.project, ("java-app", "kotlin-app")),
        ("external", args.external_kotlin_project, ("kotlin-app",)),
    ):
        if mode == "built-in" and args.native_feed:
            modules = (*modules, "jni-app")
        digests: dict[str, str] = {}
        for number in range(1, repeats + 1):
            job = f"{mode}-{number}"
            project = output / job
            shutil.copytree(
                source,
                project,
                ignore=shutil.ignore_patterns(
                    ".gradle", ".kotlin", "build", "local.properties"
                ),
            )
            if "jni-app" in modules:
                shutil.copytree(ROOT / "examples/jni-app", project / "jni-app")
                with (project / "settings.gradle").open("a") as settings:
                    settings.write("\ninclude 'jni-app'\n")
            project_root = sandbox.bind(project, "/mnt/project", writable=True)
            run(
                [
                    gradle_command,
                    "--offline",
                    "--no-daemon",
                    "--no-build-cache",
                    "--dependency-verification",
                    "strict",
                    "-Dorg.gradle.vfs.watch=false",
                    f"-Duser.home={home}",
                    f"-Djava.io.tmpdir={temp}",
                    "-Pandroid.builder.sdkDownload=false",
                    *(f":{module}:assembleDebug" for module in modules),
                ],
                output / f"{job}.log",
                runtime=sandbox,
                cwd=project_root,
                env=environment,
                allow_loopback=True,
            )
            for module in modules:
                relative = sample_apk(module)
                apk = project / relative
                verify_log = output / f"{job}-{module}-signature.log"
                run(
                    [
                        apksigner,
                        "verify",
                        "--verbose",
                        "--print-certs",
                        f"{project_root}/{relative}",
                    ],
                    verify_log,
                    runtime=sandbox,
                    cwd=project_root,
                    env=environment,
                )
                if (
                    "Verified using v2 scheme (APK Signature Scheme v2): true"
                    not in verify_log.read_text()
                ):
                    raise ValueError(f"APK Signature Scheme v2 required: {apk}")
                with ZipFile(apk) as archive:
                    entries = archive.namelist()
                    libraries = {
                        name
                        for name in entries
                        if name.startswith("lib/") and name.endswith(".so")
                    }
                    expected_libs = (
                        {"lib/x86_64/libgreeting.so"} if module == "jni-app" else set()
                    )
                    if "classes.dex" not in entries or libraries != expected_libs:
                        raise ValueError(f"Unexpected APK contents: {apk}, {libraries}")
                badging = output / f"{job}-{module}-badging.log"
                run(
                    [aapt, "dump", "badging", f"{project_root}/{relative}"],
                    badging,
                    runtime=sandbox,
                    cwd=project_root,
                    env=environment,
                )
                expected_package = "demo." + module.replace("-", "")
                identity = apk_identity(badging)
                if identity != {
                    "package": expected_package,
                    "sdkVersion": "24",
                    "targetSdkVersion": str(target_sdk),
                }:
                    raise ValueError(
                        f"Unexpected Android manifest for {apk}: {identity}"
                    )
                digest = sha256(apk)
                if module in digests and digests[module] != digest:
                    raise ValueError(
                        f"Independent offline APKs differ: {mode}/{module}"
                    )
                digests[module] = digest
        results[mode] = digests
    return results


def apk_identity(log: Path) -> dict[str, str]:
    return dict(
        re.findall(
            r"^(package|sdkVersion|targetSdkVersion):[ ]*(?:name=)?'([^']+)'",
            log.read_text(),
            re.M,
        )
    )


def apk_entries(apk: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    with ZipFile(apk) as archive:
        for entry in archive.infolist():
            if entry.filename in entries:
                raise ValueError(f"Duplicate ZIP entry in {apk}: {entry.filename}")
            entries[entry.filename] = hashlib.sha256(archive.read(entry)).hexdigest()
    return entries


def compare_reference(
    args: argparse.Namespace,
    candidate_sdk: Path,
    output: Path,
    candidate: dict[str, dict[str, str]],
) -> None:
    reference_sdk: Path = args.reference_sdk
    package_paths = [
        package
        for package in default_packages()
        if package.startswith(("platforms;", "build-tools;"))
    ]
    metadata = {
        label: {
            package: (
                sdk.joinpath(*package.split(";"), "source.properties")
                .read_text()
                .strip()
            )
            for package in package_paths
        }
        for label, sdk in (("aosstudio", candidate_sdk), ("google", reference_sdk))
    }
    reference_output = output / "google-reference"
    reference_output.mkdir()
    cache = reference_output / "gradle-cache"
    cache.mkdir()
    reference = build_samples(
        args,
        reference_sdk,
        reference_output,
        cache,
        repeats=1,
        debug_key=output / "state/home/.android/debug.keystore",
    )
    comparisons = []
    for mode, modules in candidate.items():
        for module, candidate_digest in modules.items():
            reference_digest = reference[mode][module]
            job = f"{mode}-1"
            relative = Path(job) / sample_apk(module)
            left = apk_entries(output / relative)
            right = apk_entries(reference_output / relative)
            changed = sorted(
                name for name in left.keys() & right.keys() if left[name] != right[name]
            )
            added = sorted(left.keys() - right.keys())
            missing = sorted(right.keys() - left.keys())
            signature_log = f"{job}-{module}-signature.log"
            left_certs = CERT_DIGEST.findall((output / signature_log).read_text())
            right_certs = CERT_DIGEST.findall(
                (reference_output / signature_log).read_text()
            )
            same_certificate = bool(left_certs) and left_certs == right_certs
            badging_log = f"{job}-{module}-badging.log"
            same_identity = apk_identity(output / badging_log) == apk_identity(
                reference_output / badging_log
            )
            comparisons.append(
                {
                    "sample": f"{mode}/{module}",
                    "aosstudio_sha256": candidate_digest,
                    "google_sha256": reference_digest,
                    "byte_identical": candidate_digest == reference_digest,
                    "aosstudio_only_entries": added,
                    "google_only_entries": missing,
                    "changed_entries": changed,
                    "same_signing_certificate": same_certificate,
                    "same_manifest_identity": same_identity,
                }
            )
    toolchain = {
        label: {
            "gradle_and_jdk": (root / "gradle-version.log").read_text().strip(),
            "plugins": sorted(
                {
                    line
                    for mode in candidate
                    for line in (root / f"{mode}-1.log").read_text().splitlines()
                    if line.startswith(
                        ("AGP loaded from ", "External KGP loaded from ")
                    )
                }
            ),
        }
        for label, root in (("aosstudio", output), ("google", reference_output))
    }
    report = output / "reference-comparison.json"
    report.write_text(
        json.dumps(
            {"sdk_packages": metadata, "toolchain": toolchain, "apks": comparisons},
            indent=2,
        )
        + "\n"
    )
    if any(
        not (entry["same_manifest_identity"] and entry["same_signing_certificate"])
        for entry in comparisons
    ):
        raise ValueError(
            f"APK identity differs from the Google SDK build. See {report}"
        )
    print(report)


def verify_corrupt_feed(installer: list[str], feed: Path, log: Path) -> None:
    output = log.parent
    with TemporaryDirectory(prefix=".corrupt-feed-", dir=output) as temporary:
        corrupt_feed = Path(temporary)
        stage_provider(feed, corrupt_feed, default_packages())
        asset = next(iter(sorted(corrupt_feed.glob("*.zip"))))
        with asset.open("r+b") as stream:
            first = stream.read(1)
            stream.seek(0)
            stream.write(bytes([first[0] ^ 1]))
        run([*installer, "--feed", str(corrupt_feed)], log, expected=1)
        if f"Archive checksum differs from the SDK index: {asset.name}" not in (
            log.read_text()
        ):
            raise ValueError(f"Expected a checksum rejection. See {log}")


def verify_repair(installer: list[str], feed: Path, sdk: Path) -> None:
    output = sdk.parent
    backup = output / "sdk-backup"
    adb = sdk / "platform-tools/adb"
    expected_adb = sha256(adb)
    repair = [*installer, "--repair-backup", str(backup)]
    verify_corrupt_feed(repair, feed, output / "corrupt-repair.log")
    if backup.exists() or sha256(adb) != expected_adb:
        raise ValueError("Rejected repair modified the installed SDK")

    adb.unlink()
    run([*repair, "--feed", str(feed)], output / "repair.log")
    if sha256(adb) != expected_adb:
        raise ValueError("Repair did not restore ADB from the verified feed")

    rollback = [*INSTALLER, "--destination", str(sdk), "--restore-backup", str(backup)]
    run(rollback, output / "rollback.log")
    if adb.exists() or sha256(backup / "platform-tools/adb") != expected_adb:
        raise ValueError("Rollback did not restore the pre-repair SDK")
    run(rollback, output / "restore-repaired.log")
    shutil.rmtree(backup)


def test_sdk(args: argparse.Namespace) -> Path:
    lock_digest = sha256(RELEASE)
    output: Path = args.out.parent.resolve(strict=True) / args.out.name
    protected = [args.project, args.external_kotlin_project]
    if args.reference_sdk is not None:
        protected.append(args.reference_sdk)
    if any(output.is_relative_to(path) for path in protected):
        raise ValueError(
            "Place the output outside the input projects and reference SDK"
        )
    if sys.platform == "linux":
        for path in (output.parent, args.gradle_cache):
            fs = subprocess.check_output(
                ["findmnt", "-n", "-o", "FSTYPE", "--target", str(path)], text=True
            ).strip()
            if fs in {"tmpfs", "ramfs"}:
                raise ValueError(f"Use a disk-backed build location: {path}")

    output.mkdir()
    sdk = output / "sdk"
    indexes = index_digests(args.feed)
    installer = [
        *INSTALLER,
        "--runtime" if args.runtime else "--jdk",
        str(args.runtime or args.jdk),
        "--manager",
        str(args.manager),
        "--destination",
        str(sdk),
    ]
    run([*installer, "--feed", str(args.feed)], output / "install.log")
    if sys.platform == "win32":
        rejected = output / "rejected-sdk"
        verify_corrupt_feed(
            [*installer[:-1], str(rejected)], args.feed, output / "corrupt-install.log"
        )
        if rejected.exists():
            raise ValueError("Rejected installation created an SDK")
    else:
        verify_repair(installer, args.feed, sdk)
    if index_digests(args.feed) != indexes:
        raise ValueError("SDK indexes changed during installation")
    if args.native_feed:
        run(
            [
                *installer,
                "--add",
                "--feed",
                str(args.native_feed),
                "cmake;3.31.6",
                "ndk;28.2.13676358",
            ],
            output / "install-native.log",
        )
    sandbox = SdkRuntime(args.runtime, args.jdk)
    sdk_root = sandbox.bind(sdk, "/mnt/sdk")
    tools_home = output / "tools-home"
    tools_home.mkdir()
    home = sandbox.bind(tools_home, "/mnt/tools-home", writable=True)
    for tool, version_flag in (("adb", "version"), ("fastboot", "--version")):
        executable = f"{tool}.exe" if sys.platform == "win32" else tool
        run(
            [f"{sdk_root}/platform-tools/{executable}", version_flag],
            output / f"{tool}-version.log",
            runtime=sandbox,
            cwd=sdk_root,
            env={"HOME": home, "PATH": "/usr/bin:/bin"},
        )
    results = build_samples(args, sdk, output, args.gradle_cache, repeats=2)

    manifest = output / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "format": 1,
                "component": "sdk",
                "state": "verified-offline-app-builds",
                "lock_sha256": lock_digest,
                "sdk_index_sha256": indexes,
                "apk_sha256": results,
            },
            indent=2,
        )
        + "\n"
    )
    if args.reference_sdk is not None:
        compare_reference(args, sdk, output, results)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Test the locked headless Android SDK."
    )
    for name in (
        "manager",
        "gradle",
        "gradle-cache",
        "inputs",
        "project",
        "external-kotlin-project",
    ):
        parser.add_argument(f"--{name}", type=Path, required=True)
    provider = parser.add_mutually_exclusive_group(required=True)
    provider.add_argument("--bundle", type=Path)
    provider.add_argument("--feed", type=Path)
    java = parser.add_mutually_exclusive_group(required=True)
    java.add_argument("--runtime", type=Path)
    java.add_argument("--jdk", type=Path)
    parser.add_argument("--native-libs", type=Path)
    parser.add_argument(
        "--native-feed", type=Path, help="Also verify the Linux CMake JNI sample"
    )
    parser.add_argument(
        "--reference-sdk", type=Path, help="Installed Google SDK for APK comparison"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.native_feed and (sys.platform != "linux" or args.reference_sdk):
        parser.error("Use a separate Linux run for the CMake JNI sample")
    try:
        for name in (
            "runtime",
            "jdk",
            "manager",
            "gradle",
            "gradle_cache",
            "inputs",
            "project",
            "external_kotlin_project",
            "native_libs",
            "reference_sdk",
        ):
            value = getattr(args, name)
            if value is not None:
                setattr(args, name, value.resolve(strict=True))
        if args.bundle:
            with TemporaryDirectory(
                prefix=".verify-feed-", dir=args.out.parent
            ) as work:
                bundle = Path(work)
                with tarfile.open(args.bundle) as archive:
                    archive.extractall(bundle, filter="data")
                args.feed = bundle / "feed"
                print(test_sdk(args))
        else:
            print(test_sdk(args))
    except (
        OSError,
        ValueError,
        BadZipFile,
        tarfile.TarError,
        subprocess.SubprocessError,
    ) as error:
        print(f"test-component: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
