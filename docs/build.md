# Build and install the SDK

Run the commands from the repository root on Linux x86-64 with glibc. Initialize the shared build code with `git submodule update --init`. Install Python 3.13 or newer, curl, make, unzip, util-linux and Bubblewrap. Bubblewrap needs permission to create a user namespace.

## Assemble

```sh
make build
```

The command fetches the four SDK ZIPs in [the release lock](../locks/release.json), checks their SHA-256 digests, and packages them with standard SDK Manager indexes. It writes `out/dist/aosstudio-sdk-37.0-x86_64-linux-gnu.tar.gz`. The archive uses a fixed timestamp and fixed ownership and modes, while the component ZIPs retain their published bytes. The Nightly release names the bundle `aosstudio-sdk-nightly-37.0-x86_64-linux-gnu.tar.gz`.

## Install

Check the downloaded bundle against the SHA-256 digest shown by GitHub Releases. Extract the bundle and the matching AOSStudio JDK. The installer checks each package against the size and checksum in its SDK Manager index.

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

## Verify

```sh
make verify
```

Verification fetches the locked AOSStudio JDK, AGP, Gradle and Maven dependencies. It installs the just-assembled bundle into a fresh directory and then builds the Java, built-in Kotlin and external Kotlin samples twice offline. It checks APK identity, v2 signing and pairwise reproducibility. The manifest and logs are under `out/verification`.

Pass `SDK_BUNDLE=/path/to/downloaded-bundle.tar.gz` to verify a published bundle. Check its GitHub Release digest before verification. Choose a new `SDK_TEST_OUTPUT` directory for each run.

### Compare with an installed Google SDK

The reference SDK needs the same platform and Build Tools versions. A read-only sandbox uses the reference SDK's own tools with the same AOSStudio JDK and AGP, Gradle and samples.

```sh
make verify SDK_TEST_OUTPUT=out/reference-verification REFERENCE_SDK=/path/to/google-sdk
```

The comparison records both SDK configurations, APK SHA-256 digests, ZIP entry differences, signing certificates and the application ID and API levels. A matching manifest identity and signing certificate are required. Archive-level and entry-level byte differences are reported.
