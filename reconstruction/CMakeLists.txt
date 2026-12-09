find_package(Python3 COMPONENTS Interpreter REQUIRED)
execute_process(COMMAND "${Python3_EXECUTABLE}" -c
  "import pycolmap as c; assert c.__version__ == '4.2.1' and c.has_cuda"
  RESULT_VARIABLE colmap_ready)
if(NOT colmap_ready STREQUAL "0")
  message(FATAL_ERROR "Provide Python3_EXECUTABLE with the upstream pycolmap-cuda12 4.2.1 C++ bindings")
endif()
configure_file(reconstruct.py.in panai-reconstruct @ONLY)
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-reconstruct"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
set(PANAI_COLMAP_TEST_IMAGES "" CACHE PATH "Optional overlapping photographs for the CUDA SfM/MVS test")
if(BUILD_TESTING AND PANAI_COLMAP_TEST_IMAGES)
  add_test(NAME panai-colmap-real-images COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/reconstruction/check.py" "${CMAKE_CURRENT_BINARY_DIR}/panai-reconstruct"
    "${PANAI_COLMAP_TEST_IMAGES}")
  set_tests_properties(panai-colmap-real-images PROPERTIES TIMEOUT 240)
endif()
