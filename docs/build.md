# Build and install the SDK

Run the commands from the repository root. Initialize the shared build code with `git submodule update --init`. Install Python 3.13 or newer, curl, make and unzip. Linux uses `flock` from util-linux and requires Bubblewrap with permission to create a user namespace for installation and APK verification. macOS uses the system `lockf` and `sandbox-exec`. On Windows, use a Bash environment that provides GNU Make and `flock`, and pass `PYTHON=python.exe` to Make.

## Assemble

```sh
make build
make build SDK_HOST=x86_64-macos
```

The default target matches the current machine. `SDK_HOST` selects `x86_64-linux-gnu`, `x86_64-linux-musl`, `aarch64-linux-gnu`, `aarch64-linux-musl`, `aarch64-macos`, `x86_64-macos`, `x86_64-windows`, or `aarch64-windows` for cross-assembly. The command fetches four locked SDK ZIPs, verifies their SHA-256 digests and writes `out/dist/aosstudio-sdk-37.0-<host>.tar.gz`. Each bundle has its own SDK Manager indexes and selects the corresponding native tools. The archive uses fixed timestamps, ownership and modes, while the component ZIPs retain their published bytes. [Release lock](../locks/release.json)

For offline assembly, put the four ZIPs matching the release lock in `out/release-inputs/` or pass `INPUTS=/path/to/inputs` to Make.

In the GitHub Build workflow, select the target ABIs or choose **Build all supported targets**. The default is Linux x86-64 glibc. Assembly runs on Debian for every target. The workflow also verifies the selected Linux x86-64 glibc, macOS and Windows bundles on matching hosts. Download the selected bundles from the workflow run’s **Artifacts** section. The separate **Publish catalog** workflow updates the XML indexes on Nightly.

## Install

Choose the bundle and AOSStudio JDK that match your operating system and architecture, and your libc on Linux. For a bundle downloaded from Actions, check its SHA-256 against the artifact digest for that run. Extract the bundle and the JDK. The installer checks each package against the size and checksum in its SDK Manager index.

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

Pass `SDK_BUNDLE=/path/to/downloaded-bundle.tar.gz` to verify an existing bundle. Choose a new `SDK_TEST_OUTPUT` directory for each run.

### Compare with an installed Google SDK

The reference SDK needs the same platform and Build Tools versions. A read-only sandbox uses the reference SDK's own tools with the same AOSStudio JDK and AGP, Gradle and samples.

```sh
make verify SDK_TEST_OUTPUT=out/reference-verification REFERENCE_SDK=/path/to/google-sdk
```

The comparison records both SDK configurations, APK SHA-256 digests, ZIP entry differences, signing certificates and the application ID and API levels. A matching manifest identity and signing certificate are required. Archive-level and entry-level byte differences are reported.

## Android Gradle Plugin

Each `agp;<version>` package depends on the host-independent `aosstudio` package. SDK Manager installs the shell scripts and Gradle init script under `$ANDROID_HOME/aosstudio`. To add them to an SDK that already has AGP, run `sdkmanager --install "aosstudio"`.

For offline installation, the [AGP Maven ZIP](https://github.com/aosstudio/agp/releases) is shared by all hosts. Verify the published SHA-256 and pass the original ZIP to the feed generator. For example, to add AGP 9.5.3 to an existing SDK on Linux or macOS, run the following commands.

```sh
make agp-feed ARCHIVES="/path/to/aosstudio-agp-9.5.3-maven.zip"
python3 scripts/install_sdk.py --add --feed out/agp-feed \
  --jdk /path/to/jdk --manager /path/to/bootstrap/cmdline-tools \
  --destination "$ANDROID_HOME" 'agp;9.5.3'
```

The installer adds the Maven repository under `agp/9.5.3/maven` and the [shell entry points](../README.md#use-aosstudio-agp-with-gradle) under `aosstudio`. To install multiple versions, include each ZIP in `ARCHIVES` and pass each package ID to the installer. For a fresh installation, including Windows, omit `--add` and use a new destination. The AGP feed alone supplies only the selected plugins and shell scripts.

## Native packages

CMake, the NDK and the Emulator are optional downloads. Obtain the ZIPs for the same SDK host and verify their published SHA-256 values. Create a local feed from one or more packages. The command checks the host, package revision and required contents. Choose a fresh output directory for each feed.

```sh
make native-feed ARCHIVES="/path/to/aosstudio-cmake-3.31.6-x86_64-linux-gnu.zip /path/to/aosstudio-ndk-28.2.13676358-x86_64-linux-gnu.zip"
python3 scripts/install_sdk.py --add --feed out/native-feed \
  --jdk /path/to/jdk --manager /path/to/bootstrap/cmdline-tools \
  --destination "$ANDROID_HOME" 'cmake;3.31.6' 'ndk;28.2.13676358'
```

The example adds packages to an existing Linux SDK. To install just the selected tools into a fresh directory, omit `--add`. Windows requires a fresh directory. CMake and NDK versions can coexist. AGP 9.5.3 defaults to CMake 3.22.1 when no version or `cmake.dir` is specified. Set `externalNativeBuild.cmake.version` to `3.31.6` to select that package.

To include the Emulator, add its ZIP to `ARCHIVES` and pass `emulator` to the installer. All versions use the same `emulator/` directory, so include only one Emulator ZIP per feed. System images are installed separately.

On Linux, run `make verify NATIVE_FEED=out/native-feed SDK_TEST_OUTPUT=out/verify-jni` after building the SDK. It installs both packages with SDK Manager and builds the Java, Kotlin and CMake JNI examples twice offline. The CMake project checks the selected CMake and Ninja paths. The APK check verifies signing, the x86-64 shared library and repeatable APK bytes.

## Versioned SDK catalog

Run `make catalog SDK_HOST=x86_64-linux-gnu FEED=out/catalog-gnu` with an authenticated GitHub CLI after the component repositories have published formal releases. Use a new output directory for each host and refresh. The command selects the highest AOSStudio build revision of each SDK Platform, Build Tools, AGP, CMake and NDK version. Each platform ZIP supplies its own API level (including the minor version), extension level, Layoutlib API and package revision. For the Emulator the command selects the newest upstream version available for the host, then the highest build revision of that version. Every host references the same platform and AGP ZIPs. The four default packages must match the SDK lock. The generator checks each archive's size and SHA-256 and excludes drafts, prereleases and the rolling Nightly.

The generated repository XML files contain absolute version-tag URLs. The inventory records the selected assets and their SHA-256 digests. Keep the catalogs separate by host because the SDK XML host fields cannot distinguish Linux libc variants. Offline bundles continue to use local ZIP names and the original default package list.

Each host catalog includes `addons_list-7.xml`. It points to the AVD repository's `latest` release for `sys-img2-5-x86_64.xml` on x86_64 hosts or `sys-img2-5-arm64-v8a.xml` on AArch64 hosts. Publish both image indexes before distributing the SDK catalogs. Each image index references a versioned ZIP.

After publishing the AVD indexes, run **Publish catalog** on `main` to refresh all hosts from one set of release listings. GitHub Release assets share a flat namespace, so each XML filename on the existing SDK `latest` release has a host prefix, for example `x86_64-linux-gnu-repository2-4.xml`. The client must map its standard filenames to these assets. The workflow generates all hosts before uploading changes, preserves the tag, release notes and other assets, and checks the uploaded SHA-256 digests.

All hosts must produce the same `aosstudio-gradle-<revision>.zip`. The workflow uploads and verifies this small SDK-owned archive before updating the XML files. Increase the revision in `add_gradle_scripts` when its contents change. Existing revisions cannot be overwritten and remain available to clients with cached indexes. If an upload fails, rerun the workflow to finish the remaining updates.
