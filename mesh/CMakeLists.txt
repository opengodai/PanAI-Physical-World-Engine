find_package(CGAL 6.2.1 CONFIG REQUIRED)
add_executable(panai-mesh-audit audit.cpp)
target_include_directories(panai-mesh-audit PRIVATE "${PROJECT_SOURCE_DIR}/include")
target_link_libraries(panai-mesh-audit PRIVATE CGAL::CGAL)
if(BUILD_TESTING)
  add_test(NAME panai-cgal-mesh COMMAND "${CMAKE_COMMAND}" "-DTOOL=$<TARGET_FILE:panai-mesh-audit>"
    "-DFIXTURES=${CMAKE_CURRENT_SOURCE_DIR}" -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
endif()
