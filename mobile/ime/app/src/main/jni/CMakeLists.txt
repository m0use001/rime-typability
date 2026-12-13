# Typability 自研极简宿主：librime + typability 插件 + 最小 JNI 桥。
# 骨架照搬 Trime fork（app/src/main/jni/CMakeLists.txt）已趟通的 Android 构建链，
# 差异只有一处：librime_jni（1537 行、protobuf、绑死 com.osfans.trime 包名）
# 换成 ty_jni（~250 行、纯 librime C API、返回简单类型）。
# 依赖目录（librime/boost/snappy/cmake/插件）全部是指向 fork 的 junction，勿复制。

cmake_minimum_required(VERSION 4.1)

project(typability VERSION 0.1.0 LANGUAGES C CXX)

list(PREPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/cmake")

# cmake/Rime.cmake 等模块引用此 INTERFACE target（fork 同名），必须存在
add_library(trime-reproducible-build INTERFACE IMPORTED)
set_target_properties(
  trime-reproducible-build
  PROPERTIES INTERFACE_COMPILE_OPTIONS
             "-ffile-prefix-map=${CMAKE_CURRENT_SOURCE_DIR}=.")

option(BUILD_SHARED_LIBS "Build shared libraries" OFF)
option(BUILD_TESTING "Build tests" OFF)
option(ENABLE_LOGGING "Enable logging with spdlog library" ON)

include(Boost)

if(ENABLE_LOGGING)
  set(SPDLOG_BUILD_SHARED OFF)
  set(SPDLOG_BUILD_PIC ON)
  set(SPDLOG_BUILD_EXAMPLE OFF)
  set(SPDLOG_BUILD_TESTS OFF)
  set(SPDLOG_INSTALL OFF)
  set(SPDLOG_FMT_EXTERNAL OFF)
  add_subdirectory(librime/deps/spdlog EXCLUDE_FROM_ALL)
endif()

# yaml-cpp
option(YAML_CPP_BUILD_TOOLS "Build yaml-cpp tools" OFF)
option(YAML_CPP_BUILD_TESTS "Build yaml-cpp tests" OFF)
option(YAML_CPP_INSTALL "Install yaml-cpp" OFF)
add_subdirectory(librime/deps/yaml-cpp)

# snappy + leveldb
option(SNAPPY_BUILD_TESTS "Build snappy tests" OFF)
option(SNAPPY_BUILD_BENCHMARKS "Build snappy benchmarks" OFF)
option(SNAPPY_INSTALL "Install snappy" OFF)
add_subdirectory(snappy)
set(HAVE_SNAPPY TRUE)
option(LEVELDB_BUILD_TESTS "Build leveldb tests" OFF)
option(LEVELDB_BUILD_BENCHMARKS "Build leveldb benchmarks" OFF)
option(LEVELDB_INSTALL "Install leveldb" OFF)
add_subdirectory(librime/deps/leveldb)

# marisa
add_subdirectory(librime/deps/marisa-trie)
set(LIBMARISA marisa)
option(USE_SYSTEM_MARISA "Use the system marisa library" ON)

# opencc（数据由 assets 提供，不构建 host 工具）
add_subdirectory(librime/deps/opencc)
foreach(_opencc_dir data src/tools)
  set_property(
    DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/librime/deps/opencc/${_opencc_dir}"
    PROPERTY EXCLUDE_FROM_ALL TRUE)
endforeach()
unset(_opencc_dir)
include(OpenccWorkarounds)

# keysym.h 随 librime/include 提供，供交叉编译
set(X11Keysym "${CMAKE_SOURCE_DIR}/librime/include")

include(Rime)

add_subdirectory(ty_jni)
