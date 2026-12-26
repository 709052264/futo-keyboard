add_library(rime_jni SHARED rime_jni.cc)
target_include_directories(rime_jni PRIVATE ${CMAKE_SOURCE_DIR}/librime/src ${CMAKE_BINARY_DIR}/librime/src)
target_link_libraries(rime_jni rime-static log)
