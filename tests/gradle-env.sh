#!/usr/bin/env bash
# Exercise the shell entry point and Gradle's actual repository selection offline.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out
work=$(mktemp -d "$PWD/out/gradle-env.XXXXXXXX")
export HOME="$work/user home" ANDROID_HOME="$work/android sdk"
export GRADLE_USER_HOME="$HOME/.gradle"
mkdir -p "$ANDROID_HOME" "$GRADLE_USER_HOME/init.d" "$work/project"
cp -R aosstudio "$ANDROID_HOME/"
echo 'throw new GradleException("global init script loaded")' >"$GRADLE_USER_HOME/init.d/other.init.gradle"
# shellcheck source=../aosstudio/env.sh
source "$ANDROID_HOME/aosstudio/env.sh"
test ! -e "$HOME/.gradle/init.d/agp.init.gradle"

cd "$work/project"
mkdir empty
jar cf empty.jar -C empty .
publish() {
    local repo=$1 name=$2 version=$3
    local dir="$repo/com/android/tools/build/$name/$version"
    mkdir -p "$dir"
    cp empty.jar "$dir/$name-$version.jar"
    cat >"$dir/$name-$version.pom" <<POM
<project><modelVersion>4.0.0</modelVersion><groupId>com.android.tools.build</groupId>
<artifactId>$name</artifactId><version>$version</version></project>
POM
}

for version in 9.5.2 9.5.3; do
    for name in gradle builder gradle-api; do
        publish repo "$name" "$version"
        publish "$ANDROID_HOME/agp/$version/maven" "$name" "$version"
    done
done
publish repo gradle 9.4.0

cat >settings.gradle <<'GRADLE'
pluginManagement { repositories { maven { url = uri('repo') } } }
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories { maven { url = uri('repo') } }
}
GRADLE
cat >build.gradle <<'GRADLE'
buildscript {
    repositories { maven { url = uri('repo') } }
    dependencies { classpath 'com.android.tools.build:gradle:9.5.2' }
}
def sdk = new File(System.getenv('ANDROID_HOME'), 'agp')
assert buildscript.configurations.classpath.singleFile.toPath().startsWith(sdk.toPath())
['gradle:9.5.3', 'builder:9.5.3', 'gradle-api:9.5.3', 'gradle:9.4.0'].each { coordinate ->
    def dep = dependencies.create("com.android.tools.build:$coordinate")
    def jar = configurations.detachedConfiguration(dep).singleFile
    def local = coordinate == 'gradle:9.5.3' || coordinate == 'builder:9.5.3'
    assert jar.toPath().startsWith(local ? new File(sdk, '9.5.3').toPath() : file('repo').toPath())
}
GRADLE
gradle --offline --no-daemon --console plain help

# Plugin-exclusive repositories forbid injecting any buildscript repository.
marker=com.android.application.gradle.plugin
dir="$ANDROID_HOME/agp/9.5.3/maven/com/android/application/$marker/9.5.3"
mkdir -p "$dir"
cat >"$dir/$marker-9.5.3.pom" <<POM
<project><modelVersion>4.0.0</modelVersion><groupId>com.android.application</groupId>
<artifactId>$marker</artifactId><version>9.5.3</version><packaging>pom</packaging>
<dependencies><dependency><groupId>com.android.tools.build</groupId>
<artifactId>gradle</artifactId><version>9.5.3</version></dependency></dependencies></project>
POM
cat >settings.gradle <<'GRADLE'
pluginManagement {
    repositories {
        exclusiveContent {
            forRepository { maven { url = uri('repo') } }
            filter { includeGroup('other.plugin') }
        }
    }
}
GRADLE
cat >build.gradle <<'GRADLE'
plugins { id 'com.android.application' version '9.5.3' apply false }
repositories { maven { url = uri('repo') } }
def dep = dependencies.create('com.android.tools.build:builder:9.5.3')
def jar = configurations.detachedConfiguration(dep).singleFile
assert jar.toPath().startsWith(new File(System.getProperty('aosstudio.sdk'), 'agp/9.5.3').toPath())
GRADLE
# Studio can inherit the activated shell while using a different SDK.
ide_sdk=$ANDROID_HOME
ANDROID_HOME="$work/other sdk" gradle --offline --no-daemon --console plain --configuration-cache \
    --init-script "$ide_sdk/aosstudio/agp.init.gradle" -Daosstudio.sdk="$ide_sdk" help
