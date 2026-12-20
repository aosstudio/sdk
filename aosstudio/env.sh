# Source this file in the shell that will run the project's Gradle wrapper.
if [ -z "${ANDROID_HOME:-}" ] || [ -z "${HOME:-}" ]; then
    echo "Set ANDROID_HOME and HOME before sourcing env.sh." >&2
    return 1
fi
mkdir -p "$HOME/.gradle-aosstudio/init.d" &&
    cp "$ANDROID_HOME/aosstudio/agp.init.gradle" "$HOME/.gradle-aosstudio/init.d/agp.init.gradle" &&
    export GRADLE_USER_HOME="$HOME/.gradle-aosstudio"
