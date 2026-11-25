find_package(MFEM 4.10 CONFIG REQUIRED)
add_executable(panai-elasticity solve.cpp)
target_link_libraries(panai-elasticity PRIVATE mfem)
target_include_directories(panai-elasticity PRIVATE "${PROJECT_SOURCE_DIR}/include")
if(BUILD_TESTING)
  add_test(NAME panai-elasticity-cpu COMMAND "${CMAKE_COMMAND}"
    "-DTOOL=$<TARGET_FILE:panai-elasticity>" "-DMESH=${CMAKE_CURRENT_SOURCE_DIR}/bar.mesh"
    -DDEVICE=cpu -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
  option(PANAI_TEST_FEM_CUDA "Check the elasticity benchmark with MFEM on CUDA" OFF)
  if(PANAI_TEST_FEM_CUDA)
    add_test(NAME panai-elasticity-cuda COMMAND "${CMAKE_COMMAND}"
      "-DTOOL=$<TARGET_FILE:panai-elasticity>" "-DMESH=${CMAKE_CURRENT_SOURCE_DIR}/bar.mesh"
      -DDEVICE=cuda:0 -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
  endif()
endif()
