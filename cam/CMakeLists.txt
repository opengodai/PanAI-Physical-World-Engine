find_package(OpenCAMLib CONFIG REQUIRED)
find_package(OpenCASCADE CONFIG REQUIRED)
find_package(Boost CONFIG REQUIRED)
add_executable(panai-drop-cutter toolpath.cpp)
target_include_directories(panai-drop-cutter PRIVATE "${PROJECT_SOURCE_DIR}/include")
target_link_libraries(panai-drop-cutter PRIVATE PanAI::ExactCAD OpenCAMLib::ocl Boost::headers TKMesh)
add_executable(panai-mill-motion mill-motion.cpp)
target_include_directories(panai-mill-motion PRIVATE "${PROJECT_SOURCE_DIR}/include")
add_executable(panai-mill-clearance mill-clearance.cpp)
target_include_directories(panai-mill-clearance PRIVATE "${PROJECT_SOURCE_DIR}/include")
target_link_libraries(panai-mill-clearance PRIVATE PanAI::ExactCAD TKPrim TKTopAlgo)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
  configure_file(optimize.py.in panai-mill-optimize @ONLY)
  file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-mill-optimize"
    PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
  configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/casting_artifacts.py casting_artifacts.py COPYONLY)
  if(NOT PANAI_BUILD_CASTING_FILL AND PANAI_INSTALL_APP_RUNTIME)
    install(FILES "${CMAKE_CURRENT_BINARY_DIR}/casting_artifacts.py" DESTINATION bin COMPONENT EngineRuntime)
  endif()
  add_executable(panai-mill-stock mill-stock.cpp)
  target_include_directories(panai-mill-stock PRIVATE "${PROJECT_SOURCE_DIR}/include")
  add_executable(panai-mill-inspect mill-inspect.cpp)
  target_include_directories(panai-mill-inspect PRIVATE "${PROJECT_SOURCE_DIR}/include")
  target_link_libraries(panai-mill-inspect PRIVATE PanAI::ExactCAD TKTopAlgo)
endif()
if(BUILD_TESTING)
  add_executable(panai-cam-fixture fixture.cpp)
  target_link_libraries(panai-cam-fixture PRIVATE PanAI::ExactCAD TKPrim)
  add_test(NAME panai-cam-drop-cutter COMMAND "${CMAKE_COMMAND}"
    "-DTOOL=$<TARGET_FILE:panai-drop-cutter>" "-DFIXTURE=$<TARGET_FILE:panai-cam-fixture>"
    -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
  find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
  add_test(NAME panai-cam-mill-motion COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cam/check-motion.py" "$<TARGET_FILE:panai-drop-cutter>"
    "$<TARGET_FILE:panai-cam-fixture>" "$<TARGET_FILE:panai-mill-motion>"
    "${CMAKE_CURRENT_SOURCE_DIR}/machine-example.csv")
  set_tests_properties(panai-cam-mill-motion PROPERTIES TIMEOUT 55)
  add_test(NAME panai-cam-mill-clearance COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cam/check-clearance.py" "$<TARGET_FILE:panai-cad>"
    "$<TARGET_FILE:panai-mill-motion>" "$<TARGET_FILE:panai-mill-clearance>"
    "${CMAKE_CURRENT_SOURCE_DIR}/machine-example.csv")
  set_tests_properties(panai-cam-mill-clearance PROPERTIES TIMEOUT 50)
  if(TARGET panai-mill-stock)
    add_test(NAME panai-cam-mill-stock COMMAND "${Python3_EXECUTABLE}"
      "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cam/check-stock.py" "$<TARGET_FILE:panai-cam-fixture>"
      "$<TARGET_FILE:panai-drop-cutter>" "$<TARGET_FILE:panai-mill-motion>"
      "$<TARGET_FILE:panai-mill-stock>" "${CMAKE_CURRENT_SOURCE_DIR}/machine-example.csv")
    set_tests_properties(panai-cam-mill-stock PROPERTIES TIMEOUT 50)
    add_test(NAME panai-cam-mill-inspect COMMAND "${Python3_EXECUTABLE}"
      "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cam/check-inspect.py" "$<TARGET_FILE:panai-cad>"
      "$<TARGET_FILE:panai-mill-inspect>")
    set_tests_properties(panai-cam-mill-inspect PROPERTIES TIMEOUT 30)
    add_test(NAME panai-cam-mill-optimize COMMAND "${Python3_EXECUTABLE}"
      "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cam/check-optimize.py" "$<TARGET_FILE:panai-physical-world-engine>"
      "${CMAKE_CURRENT_SOURCE_DIR}/machine-example.csv")
    set_tests_properties(panai-cam-mill-optimize PROPERTIES TIMEOUT 60)
  endif()
endif()
