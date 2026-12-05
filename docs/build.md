# Build and install the SDK

Run the commands from the repository root on Linux. Initialize the shared build code with `git submodule update --init`. Install Python 3.13 or newer, curl, make, unzip and util-linux. Installation and APK verification also use Bubblewrap with permission to create a user namespace.

## Assemble

```sh
make build
make build SDK_HOST=aarch64-linux-musl
```

The default target matches the current machine. `SDK_HOST` selects `x86_64-linux-gnu`, `x86_64-linux-musl`, `aarch64-linux-gnu`, or `aarch64-linux-musl` for cross-assembly. The command fetches four locked SDK ZIPs, verifies their SHA-256 digests and writes `out/dist/aosstudio-sdk-37.0-<host>.tar.gz`. Each bundle has its own SDK Manager indexes and selects the corresponding native tools. The archive uses fixed timestamps, ownership and modes, while the component ZIPs retain their published bytes. Nightly publishes the same filenames. [Release lock](../locks/release.json)

## Install

Choose the bundle and AOSStudio JDK that match your architecture and libc. Check the downloaded bundle against the SHA-256 digest shown by GitHub Releases, then extract it and the JDK. The installer checks each package against the size and checksum in its SDK Manager index.

```sh
bundle=/path/to/extracted-bundle
jdk=/path/to/extracted-jdk
unzip "$bundle"/feed/aosstudio-cmdline-tools-*.zip -d /path/to/bootstrap
python3 scripts/install_sdk.py \
  --feed "$bundle/feed" \
  --jdk "$jdk" --manager /path/to/bootstrap/cmdline-tools \
  --destination /path/to/new-sdk
```

The destination's parent must already exist. Append exact SDK package IDs to select packages, for example `'platforms;android-37.0'`. Run `python3 scripts/install_sdk.py --default-packages` to list the default IDs. Pass `--add` with an existing AOSStudio SDK path to install additional packages.

To repair an existing installation, add `--repair-backup /path/to/sdk-backup` to the install command. Choose a new backup directory next to the SDK. To roll back, run `python3 scripts/install_sdk.py --destination /path/to/sdk --restore-backup /path/to/sdk-backup`.

## Verify

```sh
make verify
```

Run verification on a machine matching the bundle. CI runs the full APK verification on Debian x86-64 glibc. Verification fetches the locked AOSStudio JDK, AGP, Gradle and Maven dependencies. It installs the bundle into a fresh SDK, checks that a corrupt archive leaves the installed SDK intact, and exercises repair and rollback. It runs ADB and Fastboot version checks, then builds the Java, built-in Kotlin and external Kotlin samples twice offline and checks APK identity, v2 signing and pairwise reproducibility. The manifest and logs are under `out/verification`.

Pass `SDK_BUNDLE=/path/to/downloaded-bundle.tar.gz` to verify a published bundle. Check its GitHub Release digest before verification. Choose a new `SDK_TEST_OUTPUT` directory for each run.

### Compare with an installed Google SDK

The reference SDK needs the same platform and Build Tools versions. A read-only sandbox uses the reference SDK's own tools with the same AOSStudio JDK and AGP, Gradle and samples.

```sh
make verify SDK_TEST_OUTPUT=out/reference-verification REFERENCE_SDK=/path/to/google-sdk
```

The comparison records both SDK configurations, APK SHA-256 digests, ZIP entry differences, signing certificates and the application ID and API levels. A matching manifest identity and signing certificate are required. Archive-level and entry-level byte differences are reported.
