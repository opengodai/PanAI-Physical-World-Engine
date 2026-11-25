find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
configure_file(project.py.in panai-project @ONLY)
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-project"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
if(BUILD_TESTING)
  add_test(NAME panai-project-revisions COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/check.py"
    "${CMAKE_CURRENT_BINARY_DIR}/panai-project")
endif()
