project(rime-typability)
cmake_minimum_required(VERSION 3.10)

# Typability 适配层：Rime 合并插件（编入 rime.dll / rime-static）。
# 职责：拿上下文/音节 → 要候选 → 把候选塞回去。
#   Windows：http_client.h 走 WinSock POST 到本地 sidecar
#   Android ：http_client.h 转调 inference_android.cc（进程内 ORT 直推）
# 模板取自 librime rime-new-plugin.sh 官方骨架。

aux_source_directory(src typability_src)

add_library(rime-typability-objs OBJECT ${typability_src})

if(MSVC)
  # 源文件含 UTF-8 中文注释，MSVC 默认按 GBK 读会解析错乱
  target_compile_options(rime-typability-objs PRIVATE /utf-8)
elseif(ANDROID)
  # ORT C/C++ 头（vendor 自 onnxruntime-android 1.32.0，MIT）+ 异常
  target_include_directories(rime-typability-objs
    PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
  target_compile_options(rime-typability-objs PRIVATE -fexceptions)
endif()

if(BUILD_SHARED_LIBS)
  set_target_properties(rime-typability-objs
    PROPERTIES
    POSITION_INDEPENDENT_CODE ON)
endif()

# Android：进程内推理链 libonnxruntime.so（IMPORTED；.so 从 ORT Android AAR
# 解压，按 ABI 放 src/ort/lib/<abi>/）。符号在 rime_jni 最终链接时解析。
if(ANDROID AND NOT TARGET typability_ort)
  add_library(typability_ort SHARED IMPORTED)
  # IMPORTED 默认目录作用域——rime_jni（兄弟目录）看不到会退化成 -l 裸名，
  # 链接器找不到。提升为全局。
  set_target_properties(typability_ort PROPERTIES
    IMPORTED_GLOBAL TRUE
    IMPORTED_LOCATION
      ${CMAKE_CURRENT_SOURCE_DIR}/src/ort/lib/${ANDROID_ABI}/libonnxruntime.so)
endif()

set(plugin_name rime-typability PARENT_SCOPE)
set(plugin_objs $<TARGET_OBJECTS:rime-typability-objs> PARENT_SCOPE)
if(ANDROID)
  set(plugin_deps ${rime_library} typability_ort PARENT_SCOPE)
else()
  set(plugin_deps ${rime_library} PARENT_SCOPE)
endif()
set(plugin_modules "typability" PARENT_SCOPE)
