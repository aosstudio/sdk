# Build and install the SDK

Run the commands from the repository root. Initialize the shared build code with `git submodule update --init`. Install Python 3.13 or newer, curl, make and unzip. Linux uses `flock` from util-linux and requires Bubblewrap with permission to create a user namespace for installation and APK verification. macOS uses the system `lockf` and `sandbox-exec`. On Windows, use a Bash environment that provides GNU Make and `flock`, and pass `PYTHON=python.exe` to Make.

## Assemble

```sh
make build
make build SDK_HOST=x86_64-macos
```

The default target matches the current machine. `SDK_HOST` selects `x86_64-linux-gnu`, `x86_64-linux-musl`, `aarch64-linux-gnu`, `aarch64-linux-musl`, `aarch64-macos`, `x86_64-macos`, `x86_64-windows`, or `aarch64-windows` for cross-assembly. The command fetches four locked SDK ZIPs, verifies their SHA-256 digests and writes `out/dist/aosstudio-sdk-37.0-<host>.tar.gz`. Each bundle has its own SDK Manager indexes and selects the corresponding native tools. The archive uses fixed timestamps, ownership and modes, while the component ZIPs retain their published bytes. Nightly publishes the same filenames. [Release lock](../locks/release.json)

For offline assembly, put the four ZIPs matching the release lock in `out/release-inputs/` or pass `INPUTS=/path/to/inputs` to Make.

In the GitHub Build workflow, select the target ABIs or choose **Build all supported targets**. The default is Linux x86-64 glibc. Assembly runs on Debian for every target. The workflow also verifies the selected Linux x86-64 glibc, macOS and Windows bundles on matching hosts. Builds on the default branch publish only the selected bundles to Nightly.

## Install

Choose the bundle and AOSStudio JDK that match your operating system and architecture, and your libc on Linux. Check the downloaded bundle against the SHA-256 digest shown by GitHub Releases, then extract it and the JDK. The installer checks each package against the size and checksum in its SDK Manager index.

```sh
bundle=/path/to/extracted-bundle
jdk=/path/to/extracted-jdk
unzip "$bundle"/feed/aosstudio-cmdline-tools-*.zip -d /path/to/bootstrap
python3 scripts/install_sdk.py \
  --feed "$bundle/feed" \
  --jdk "$jdk" --manager /path/to/bootstrap/cmdline-tools \
  --destination /path/to/new-sdk
```

The destination's parent must already exist. Repair, rollback, and `--add` require a filesystem that supports atomic directory swaps, such as APFS on macOS. Append exact SDK package IDs to select packages, for example `'platforms;android-37.0'`. Run `python3 scripts/install_sdk.py --default-packages` to list the default IDs. Pass `--add` with an existing AOSStudio SDK path to install additional packages.

On Windows, use `Expand-Archive` to extract the Command-Line Tools ZIP and run `python.exe scripts/install_sdk.py` with the same arguments. Use a fresh SDK destination. The Windows verifier uses the matching JDK and tool launchers with an isolated working directory and Gradle's offline mode.

To repair an existing installation, add `--repair-backup /path/to/sdk-backup` to the install command. Choose a new backup directory next to the SDK. To roll back, run `python3 scripts/install_sdk.py --destination /path/to/sdk --restore-backup /path/to/sdk-backup`.

## Verify

```sh
make verify
```

Run verification with Python and a JDK matching the bundle's architecture. CI runs the full APK verification on Debian x86-64 glibc and on both macOS architectures using the Xcode 27.2 runner. Intel verification on Apple Silicon uses Rosetta. The Intel bundle's archive names and checksums identify its components for the installer. Its index omits SDK Manager's CPU filter so the Intel JDK can install the bundle under Rosetta. Verification fetches the locked AOSStudio JDK, AGP, Gradle and Maven dependencies. It installs the bundle into a fresh SDK, checks that a corrupt archive leaves the installed SDK intact, and exercises repair and rollback. It runs ADB and Fastboot version checks, then builds the Java, built-in Kotlin and external Kotlin samples twice offline and checks APK identity, v2 signing and pairwise reproducibility. The manifest and logs are under `out/verification`.

Pass `SDK_BUNDLE=/path/to/downloaded-bundle.tar.gz` to verify a published bundle. Check its GitHub Release digest before verification. Choose a new `SDK_TEST_OUTPUT` directory for each run.

### Compare with an installed Google SDK

The reference SDK needs the same platform and Build Tools versions. A read-only sandbox uses the reference SDK's own tools with the same AOSStudio JDK and AGP, Gradle and samples.

```sh
make verify SDK_TEST_OUTPUT=out/reference-verification REFERENCE_SDK=/path/to/google-sdk
```

The comparison records both SDK configurations, APK SHA-256 digests, ZIP entry differences, signing certificates and the application ID and API levels. A matching manifest identity and signing certificate are required. Archive-level and entry-level byte differences are reported.
