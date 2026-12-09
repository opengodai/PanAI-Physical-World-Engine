cmake_minimum_required(VERSION 3.24)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  project(PanAIIfcDocument VERSION 0.8.8.2 LANGUAGES CXX)
  include(CTest)
endif()
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR OR CMAKE_PROJECT_NAME STREQUAL "PanAIBuildingSDK")
  include(CMakePackageConfigHelpers)
  set(panai_cmake_package lib/cmake/PanAIIfcDocument)
endif()
set(PANAI_IFC_SHARED_INCLUDE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../include" CACHE PATH
  "Directory containing the shared PanAI staged-file header")
set(PANAI_IFC_TEST_FIXTURE "${CMAKE_CURRENT_SOURCE_DIR}/../formats/fixtures/baseplate.ifc" CACHE FILEPATH
  "Building IFC fixture for native save/reopen tests")
find_package(IfcOpenShell 0.9.0 EXACT CONFIG REQUIRED)
add_library(panai-ifc-document STATIC document.cpp column.cpp)
add_library(PanAI::IfcDocument ALIAS panai-ifc-document)
target_include_directories(panai-ifc-document PRIVATE "${PANAI_IFC_SHARED_INCLUDE_DIR}")
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR OR CMAKE_PROJECT_NAME STREQUAL "PanAIBuildingSDK")
  set_target_properties(panai-ifc-document PROPERTIES EXPORT_NAME IfcDocument)
  target_compile_features(panai-ifc-document PUBLIC cxx_std_17)
  target_include_directories(panai-ifc-document PUBLIC
    "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}>"
    "$<INSTALL_INTERFACE:include>" "$<INSTALL_INTERFACE:include/panai/ifc>")
  install(TARGETS panai-ifc-document EXPORT PanAIIfcDocumentTargets ARCHIVE DESTINATION lib COMPONENT EngineSDK)
  install(EXPORT PanAIIfcDocumentTargets DESTINATION "${panai_cmake_package}" NAMESPACE PanAI:: COMPONENT EngineSDK)
  install(FILES document.hpp DESTINATION include/panai/ifc COMPONENT EngineSDK)
  configure_package_config_file(PanAIIfcDocumentConfig.cmake.in
    "${CMAKE_CURRENT_BINARY_DIR}/PanAIIfcDocumentConfig.cmake" INSTALL_DESTINATION "${panai_cmake_package}")
  write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/PanAIIfcDocumentConfigVersion.cmake"
    VERSION "${PROJECT_VERSION}" COMPATIBILITY SameMinorVersion)
  install(FILES "${CMAKE_CURRENT_BINARY_DIR}/PanAIIfcDocumentConfig.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/PanAIIfcDocumentConfigVersion.cmake"
    DESTINATION "${panai_cmake_package}" COMPONENT EngineSDK)
else()
  panai_install_adapter(panai-ifc-document IfcDocument ifc document.hpp)
endif()
target_link_libraries(panai-ifc-document PRIVATE IfcOpenShell::IfcParse IfcOpenShell::parse_schema_ifc4)
add_executable(panai-ifc main.cpp)
target_link_libraries(panai-ifc PRIVATE PanAI::IfcDocument)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR OR CMAKE_PROJECT_NAME STREQUAL "PanAIBuildingSDK")
  # The standalone install consumes the existing external IfcOpenShell SDK.
  set_target_properties(panai-ifc PROPERTIES INSTALL_RPATH_USE_LINK_PATH TRUE)
  install(TARGETS panai-ifc RUNTIME DESTINATION bin COMPONENT EngineRuntime)
endif()
if(BUILD_TESTING)
  add_test(NAME panai-ifc-edit-reopen COMMAND "${CMAKE_COMMAND}"
    "-DTOOL=$<TARGET_FILE:panai-ifc>"
    "-DFIXTURE=${PANAI_IFC_TEST_FIXTURE}"
    -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
endif()
