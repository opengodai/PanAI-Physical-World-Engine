find_package(IfcOpenShell 0.9.0 EXACT CONFIG REQUIRED)
add_library(panai-ifc-document STATIC document.cpp column.cpp)
add_library(PanAI::IfcDocument ALIAS panai-ifc-document)
target_include_directories(panai-ifc-document PRIVATE "${PROJECT_SOURCE_DIR}/include")
panai_install_adapter(panai-ifc-document IfcDocument ifc document.hpp)
target_link_libraries(panai-ifc-document PRIVATE IfcOpenShell::IfcParse IfcOpenShell::parse_schema_ifc4)
add_executable(panai-ifc main.cpp)
target_link_libraries(panai-ifc PRIVATE PanAI::IfcDocument)
if(BUILD_TESTING)
  add_test(NAME panai-ifc-edit-reopen COMMAND "${CMAKE_COMMAND}"
    "-DTOOL=$<TARGET_FILE:panai-ifc>"
    "-DFIXTURE=${PROJECT_SOURCE_DIR}/formats/fixtures/baseplate.ifc"
    -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
endif()
