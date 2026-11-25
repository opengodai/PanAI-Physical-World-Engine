find_package(MFEM 4.10 CONFIG REQUIRED)
add_executable(panai-elasticity solve.cpp)
target_link_libraries(panai-elasticity PRIVATE mfem)
target_include_directories(panai-elasticity PRIVATE "${PROJECT_SOURCE_DIR}/include")
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  add_executable(panai-casting-thermal casting-thermal.cpp)
  target_include_directories(panai-casting-thermal PRIVATE "${PROJECT_SOURCE_DIR}/include")
  target_link_libraries(panai-casting-thermal PRIVATE mfem)
  if(TARGET panai-casting-cuda)
    target_compile_definitions(panai-casting-thermal PRIVATE PANAI_CASTING_HAS_CUDA)
    target_link_libraries(panai-casting-thermal PRIVATE panai-casting-cuda)
  endif()
  add_executable(panai-casting-calibrate casting-calibrate.cpp)
  target_include_directories(panai-casting-calibrate PRIVATE "${PROJECT_SOURCE_DIR}/include")
  target_link_libraries(panai-casting-calibrate PRIVATE mfem)
  if(BUILD_TESTING)
    find_package(Python3 COMPONENTS Interpreter REQUIRED)
    add_test(NAME panai-casting-enthalpy COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/check-thermal.py" "$<TARGET_FILE:panai-casting-thermal>"
      "${CMAKE_CURRENT_SOURCE_DIR}/bar.mesh")
    add_test(NAME panai-casting-calibration COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/check-calibration.py" "$<TARGET_FILE:panai-casting-calibrate>"
      "${CMAKE_CURRENT_SOURCE_DIR}/bar.mesh")
  endif()
endif()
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
