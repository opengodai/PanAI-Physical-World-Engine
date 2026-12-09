cmake_minimum_required(VERSION 3.24)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  project(PanAIThermalExchange VERSION 0.8.8.3 LANGUAGES CXX)
  include(CTest)
  option(PANAI_BUILD_THERMAL_CUDA "Enable the optional civil thermal CUDA backend" OFF)
  if(PANAI_BUILD_THERMAL_CUDA)
    enable_language(CUDA)
  endif()
endif()
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR OR CMAKE_PROJECT_NAME STREQUAL "PanAIBuildingSDK")
  set(panai_cmake_package lib/cmake/PanAIThermalExchange)
  include(CMakePackageConfigHelpers)
  configure_package_config_file(PanAIThermalExchangeConfig.cmake.in
    "${CMAKE_CURRENT_BINARY_DIR}/PanAIThermalExchangeConfig.cmake"
    INSTALL_DESTINATION "${panai_cmake_package}")
  write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/PanAIThermalExchangeConfigVersion.cmake"
    VERSION "${PROJECT_VERSION}" COMPATIBILITY SameMinorVersion)
  install(FILES "${CMAKE_CURRENT_BINARY_DIR}/PanAIThermalExchangeConfig.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/PanAIThermalExchangeConfigVersion.cmake"
    DESTINATION "${panai_cmake_package}" COMPONENT EngineSDK)
endif()

find_package(Threads REQUIRED)
add_library(panai-thermal-exchange SHARED thermal_exchange.cpp thermal_network.cpp)
add_library(PanAI::ThermalExchange ALIAS panai-thermal-exchange)
set_target_properties(panai-thermal-exchange PROPERTIES
  EXPORT_NAME ThermalExchange BUILD_WITH_INSTALL_RPATH TRUE)
target_include_directories(panai-thermal-exchange PUBLIC
  "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>" "$<INSTALL_INTERFACE:include>")
target_link_libraries(panai-thermal-exchange PRIVATE Threads::Threads)
target_compile_features(panai-thermal-exchange PRIVATE cxx_std_17)
if(PANAI_BUILD_THERMAL_CUDA)
  target_sources(panai-thermal-exchange PRIVATE thermal_exchange_cuda.cu)
  set_target_properties(panai-thermal-exchange PROPERTIES CUDA_STANDARD 17 CUDA_STANDARD_REQUIRED ON)
endif()

install(TARGETS panai-thermal-exchange LIBRARY DESTINATION bin COMPONENT EngineRuntime)
install(TARGETS panai-thermal-exchange EXPORT PanAIThermalExchangeTargets
  LIBRARY DESTINATION lib COMPONENT EngineSDK)
install(EXPORT PanAIThermalExchangeTargets DESTINATION "${panai_cmake_package}" NAMESPACE PanAI:: COMPONENT EngineSDK)
install(FILES include/panai/thermal_exchange.h DESTINATION include/panai COMPONENT EngineSDK)

if(BUILD_TESTING)
  add_executable(panai-native-thermal-smoke tests/thermal_smoke.cpp)
  target_link_libraries(panai-native-thermal-smoke PRIVATE PanAI::ThermalExchange)
  if(PANAI_BUILD_THERMAL_CUDA)
    target_compile_definitions(panai-native-thermal-smoke PRIVATE PANAI_TEST_THERMAL_CUDA)
  endif()
  add_test(NAME panai-native-thermal-smoke COMMAND panai-native-thermal-smoke)
endif()
