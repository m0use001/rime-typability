# 最小 JNI 桥：链 rime-static（含全部插件）+ Opencc。
# 产物 libtyrime.so 由 Kotlin 侧 System.loadLibrary("tyrime") 加载。
find_package(Opencc REQUIRED)

add_library(tyrime SHARED ty_jni.cc)

target_link_libraries(tyrime PRIVATE rime-static ${Opencc_LIBRARY})
target_link_options(tyrime PRIVATE "LINKER:--build-id=none")

target_include_directories(tyrime PRIVATE
  "${CMAKE_BINARY_DIR}/librime/src"
  "${CMAKE_SOURCE_DIR}/librime/src"
  "${CMAKE_SOURCE_DIR}/typability/src"   # inference_android.h（异步推理入口）
  "${X11Keysym}"
  "${Opencc_INCLUDE_PATH}"
)
