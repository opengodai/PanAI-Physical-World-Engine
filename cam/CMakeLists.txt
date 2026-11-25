find_package(OpenCAMLib CONFIG REQUIRED)
find_package(OpenCASCADE CONFIG REQUIRED)
find_package(Boost CONFIG REQUIRED)
add_executable(panai-drop-cutter toolpath.cpp)
target_include_directories(panai-drop-cutter PRIVATE "${PROJECT_SOURCE_DIR}/include")
target_link_libraries(panai-drop-cutter PRIVATE PanAI::ExactCAD OpenCAMLib::ocl Boost::headers TKMesh)
if(BUILD_TESTING)
  add_executable(panai-cam-fixture fixture.cpp)
  target_link_libraries(panai-cam-fixture PRIVATE PanAI::ExactCAD TKPrim)
  add_test(NAME panai-cam-drop-cutter COMMAND "${CMAKE_COMMAND}"
    "-DTOOL=$<TARGET_FILE:panai-drop-cutter>" "-DFIXTURE=$<TARGET_FILE:panai-cam-fixture>"
    -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
endif()
