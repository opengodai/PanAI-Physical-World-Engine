set(PANAI_PHYSX_SAMPLE_HEADERS "" CACHE PATH "OVPhysX SDK samples/c_samples/common")
set(OVPHYSX_FETCH_OVSTAGE OFF)
find_package(ovphysx CONFIG REQUIRED)
find_package(CUDAToolkit REQUIRED)
if(NOT EXISTS "${PANAI_PHYSX_SAMPLE_HEADERS}/ovstage_sample.h")
  message(FATAL_ERROR "Set PANAI_PHYSX_SAMPLE_HEADERS to the pinned OVPhysX SDK's sample headers")
endif()
add_executable(panai-physx-simulate simulate.cpp)
target_include_directories(panai-physx-simulate PRIVATE "${PANAI_PHYSX_SAMPLE_HEADERS}")
target_include_directories(panai-physx-simulate PRIVATE "${PROJECT_SOURCE_DIR}/include")
target_link_libraries(panai-physx-simulate PRIVATE ovphysx::ovphysx ovphysx::ovstage CUDA::cudart)
if(BUILD_TESTING)
  add_test(NAME panai-physx-rigid-body
    COMMAND "${CMAKE_COMMAND}" "-DTOOL=$<TARGET_FILE:panai-physx-simulate>"
      "-DSCENE=${CMAKE_CURRENT_SOURCE_DIR}/falling-cube.usda"
      -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
  set_tests_properties(panai-physx-rigid-body PROPERTIES TIMEOUT 40)
  add_test(NAME panai-physx-joint-drive COMMAND "${CMAKE_COMMAND}" "-DTOOL=$<TARGET_FILE:panai-physx-simulate>"
    "-DSCENE=${CMAKE_CURRENT_SOURCE_DIR}/hinge.usda" -P "${CMAKE_CURRENT_SOURCE_DIR}/check-joint.cmake")
  set_tests_properties(panai-physx-joint-drive PROPERTIES TIMEOUT 65)
endif()
