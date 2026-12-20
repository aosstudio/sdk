cmake_minimum_required(VERSION 3.22)
project(SdkJni LANGUAGES CXX)

set(sdk_bin "$ENV{ANDROID_HOME}/cmake/3.31.6/bin")
cmake_path(CONVERT "${sdk_bin}" TO_CMAKE_PATH_LIST sdk_bin)
foreach(tool IN ITEMS CMAKE_COMMAND CMAKE_MAKE_PROGRAM)
    cmake_path(GET ${tool} PARENT_PATH tool_dir)
    if(NOT tool_dir STREQUAL sdk_bin)
        message(FATAL_ERROR "Expected ${tool} in ${sdk_bin}, got ${${tool}}")
    endif()
endforeach()

add_library(greeting SHARED greeting.cpp)
