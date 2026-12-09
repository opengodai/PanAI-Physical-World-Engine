find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/foam_state.py foam_state.py COPYONLY)
configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/casting_artifacts.py casting_artifacts.py COPYONLY)
configure_file(feedback.py.in panai-casting-feedback @ONLY)
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-casting-feedback"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
if(PANAI_INSTALL_APP_RUNTIME)
  install(FILES "${CMAKE_CURRENT_BINARY_DIR}/foam_state.py" "${CMAKE_CURRENT_BINARY_DIR}/casting_artifacts.py" DESTINATION bin COMPONENT EngineRuntime)
endif()
configure_file(fill.py.in panai-casting-fill @ONLY)
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-casting-fill"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
if(TARGET panai-casting-thermal AND TARGET panai-casting-mesh)
  configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/foam_runtime.py panai_foam_runtime.py COPYONLY)
  if(PANAI_INSTALL_APP_RUNTIME)
    install(FILES "${CMAKE_CURRENT_BINARY_DIR}/panai_foam_runtime.py" DESTINATION bin COMPONENT EngineRuntime)
  endif()
  configure_file(optimize.py.in panai-casting-optimize @ONLY)
  file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-casting-optimize"
    PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
  configure_file(study.py.in panai-casting-study @ONLY)
  file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-casting-study"
    PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
endif()
set(PANAI_OPENFOAM_BIN "" CACHE PATH "Optional OpenFOAM 13 bin directory for the native filling regression")
if(BUILD_TESTING AND PANAI_OPENFOAM_BIN AND TARGET panai-casting-mesh)
  if(TARGET panai-casting-thermal)
    add_test(NAME panai-casting-discrete-optimum COMMAND "${Python3_EXECUTABLE}"
      "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/check-optimize.py" "$<TARGET_FILE:panai-physical-world-engine>")
    set_tests_properties(panai-casting-discrete-optimum PROPERTIES TIMEOUT 240)
  endif()
  add_test(NAME panai-casting-openfoam COMMAND "${Python3_EXECUTABLE}" "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/check-fill.py"
    "$<TARGET_FILE:panai-physical-world-engine>" "${PANAI_OPENFOAM_BIN}")
  set_tests_properties(panai-casting-openfoam PROPERTIES TIMEOUT 95)
endif()

set(PANAI_TEST_CASTING_CUDA_DEVICES "" CACHE STRING "CUDA ordinals for the real casting work-order test (for example 0,1)")
if(BUILD_TESTING AND TARGET panai-casting-foam AND TARGET panai-casting-thermal
   AND TARGET panai-casting-mesh AND PANAI_OPENFOAM_BIN AND NOT PANAI_TEST_CASTING_CUDA_DEVICES STREQUAL "")
  add_test(NAME panai-casting-cuda-work-order
    COMMAND "${Python3_EXECUTABLE}" "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/check-cuda.py"
            "$<TARGET_FILE:panai-physical-world-engine>" "${PANAI_OPENFOAM_BIN}" "${PANAI_TEST_CASTING_CUDA_DEVICES}")
  set_tests_properties(panai-casting-cuda-work-order PROPERTIES TIMEOUT 600)
endif()
