find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
configure_file(foam_state.py foam_state.py COPYONLY)
configure_file(casting_artifacts.py casting_artifacts.py COPYONLY)
configure_file(feedback.py.in panai-casting-feedback @ONLY)
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-casting-feedback"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
install(FILES foam_state.py casting_artifacts.py DESTINATION bin COMPONENT EngineRuntime)
configure_file(fill.py.in panai-casting-fill @ONLY)
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-casting-fill"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
if(TARGET panai-casting-thermal AND TARGET panai-casting-mesh)
  configure_file(study.py.in panai-casting-study @ONLY)
  file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-casting-study"
    PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
endif()
set(PANAI_OPENFOAM_BIN "" CACHE PATH "Optional OpenFOAM 13 bin directory for the native filling regression")
if(BUILD_TESTING AND PANAI_OPENFOAM_BIN AND TARGET panai-casting-mesh)
  add_test(NAME panai-casting-openfoam COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/check-fill.py"
    "$<TARGET_FILE:panai-physical-world-engine>" "${PANAI_OPENFOAM_BIN}")
  set_tests_properties(panai-casting-openfoam PROPERTIES TIMEOUT 95)
endif()
