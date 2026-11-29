project(rime-typability)
cmake_minimum_required(VERSION 3.10)

# Typability 适配层：Rime 合并插件（编入 rime.dll）。
# 职责：拿上下文/音节 → 调引擎进程 → 把候选塞回去。写完即冻结（见 docs 技术方案）。
# 模板取自 librime rime-new-plugin.sh 官方骨架。

aux_source_directory(src typability_src)

add_library(rime-typability-objs OBJECT ${typability_src})
# 源文件含 UTF-8 中文注释，MSVC 默认按 GBK 读会解析错乱
target_compile_options(rime-typability-objs PRIVATE /utf-8)
if(BUILD_SHARED_LIBS)
  set_target_properties(rime-typability-objs
    PROPERTIES
    POSITION_INDEPENDENT_CODE ON)
endif()

set(plugin_name rime-typability PARENT_SCOPE)
set(plugin_objs $<TARGET_OBJECTS:rime-typability-objs> PARENT_SCOPE)
set(plugin_deps ${rime_library} PARENT_SCOPE)
set(plugin_modules "typability" PARENT_SCOPE)
