# AOSStudio SDK

AOSStudio SDK provides command-line Android™ development tools for Linux x86-64 and ARM64 with glibc or musl, macOS 12 or later on Intel and Apple Silicon, and Windows x64 and ARM64. It targets API 37.0 and includes the SDK platform, Build Tools, Platform Tools and Command-Line Tools. The SDK installs offline from a local SDK repository.

[LICENSE](LICENSE) covers this repository's assembly and installation code. Distributed SDK components retain their upstream licenses and notices.

Android is a trademark of Google LLC.

## Use AOSStudio AGP with Gradle

Set `ANDROID_HOME` to your SDK directory. Copy this repository's [aosstudio](aosstudio) directory into the SDK root. Extract the [AOSStudio AGP release](https://github.com/aosstudio/agp/releases) matching your project's version so its Maven repository is at `$ANDROID_HOME/agp/<version>/maven`. For example, to install version 9.5.3 on Linux or macOS, run the following commands from the download directory.

```sh
mkdir -p "$ANDROID_HOME/agp/9.5.3"
tar -xzf aosstudio-agp-9.5.3-maven.tar.gz -C "$ANDROID_HOME/agp/9.5.3" --strip-components=1
```

Run the command for your shell, then use your project's usual Gradle wrapper.

| Shell | Command |
| --- | --- |
| Bash or Zsh | `. "$ANDROID_HOME/aosstudio/env.sh"` |
| PowerShell | `& "$env:ANDROID_HOME\aosstudio\env.ps1"` |
| Command Prompt | `call "%ANDROID_HOME%\aosstudio\env.cmd"` |

Multiple AGP versions can coexist. Gradle prefers the installed version matching the project's request. Other versions and dependencies still use the project's repositories.

The command sets `GRADLE_USER_HOME` to `~/.gradle-aosstudio` for the current shell. This directory has its own caches, properties and init scripts. The first build may download Gradle and dependencies again. Open a new shell to return to your usual Gradle environment.
