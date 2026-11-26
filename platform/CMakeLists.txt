find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
configure_file(app.py.in panai-platform @ONLY)
foreach(asset index.html app.js app.css)
  configure_file("web/${asset}" "web/${asset}" COPYONLY)
endforeach()
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-platform"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
install(DIRECTORY web DESTINATION bin COMPONENT EngineRuntime)
