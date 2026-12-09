cmake_minimum_required(VERSION 3.24)
project(PanAIBuildingSDK VERSION 0.8.8.2 LANGUAGES CXX)
include(CTest)
include(CMakePackageConfigHelpers)

# This standalone entry point is intentionally limited to building document
# editing and existing CPU building heat calculations.
set(PANAI_BUILD_THERMAL_CUDA OFF)
get_filename_component(_panai_root "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/../thermal" thermal)
add_subdirectory("${_panai_root}/ifc" ifc)

set(_panai_package_dir lib/cmake/PanAIBuildingSDK)
configure_package_config_file(PanAIBuildingSDKConfig.cmake.in
  "${CMAKE_CURRENT_BINARY_DIR}/PanAIBuildingSDKConfig.cmake"
  INSTALL_DESTINATION "${_panai_package_dir}")
write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/PanAIBuildingSDKConfigVersion.cmake"
  VERSION "${PROJECT_VERSION}" COMPATIBILITY ExactVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/PanAIBuildingSDKConfig.cmake"
  "${CMAKE_CURRENT_BINARY_DIR}/PanAIBuildingSDKConfigVersion.cmake"
  DESTINATION "${_panai_package_dir}" COMPONENT EngineSDK)
foreach(component IN ITEMS EngineSDK EngineRuntime)
  install(FILES "${_panai_root}/LICENSE.md" "${_panai_root}/THIRD_PARTY_NOTICES.md"
    DESTINATION share/panai/building-sdk COMPONENT "${component}")
endforeach()
