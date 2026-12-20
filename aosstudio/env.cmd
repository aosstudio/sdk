@if not defined ANDROID_HOME (
    echo Set ANDROID_HOME before running env.cmd. 1>&2
    exit /b 1
)
@if not exist "%USERPROFILE%\.gradle-aosstudio\init.d\" (
    mkdir "%USERPROFILE%\.gradle-aosstudio\init.d" || exit /b 1
)
@copy /y "%ANDROID_HOME%\aosstudio\agp.init.gradle" "%USERPROFILE%\.gradle-aosstudio\init.d\" >nul || exit /b 1
@set "GRADLE_USER_HOME=%USERPROFILE%\.gradle-aosstudio"
