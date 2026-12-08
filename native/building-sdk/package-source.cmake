# This archive contains only building SDK sources and its building test assets.
cmake_minimum_required(VERSION 3.24)
if(NOT DEFINED OUTPUT OR NOT IS_ABSOLUTE "${OUTPUT}")
  message(FATAL_ERROR "Set OUTPUT to an absolute archive path")
endif()
if(EXISTS "${OUTPUT}")
  message(FATAL_ERROR "Refusing to replace an existing archive")
endif()
get_filename_component(root "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
set(files
  LICENSE.md THIRD_PARTY_NOTICES.md
  native/building-sdk/CMakeLists.txt
  native/building-sdk/PanAIBuildingSDKConfig.cmake.in
  native/building-sdk/package-source.cmake
  native/building-sdk/verify-delivery.sh
  native/building-sdk/README.md
  native/building-sdk/tests/consumer/CMakeLists.txt
  native/building-sdk/tests/consumer/main.cpp
  native/thermal/CMakeLists.txt native/thermal/PanAIThermalExchangeConfig.cmake.in
  native/thermal/include/panai/thermal_exchange.h native/thermal/tests/thermal_smoke.cpp
  native/thermal/thermal_exchange.cpp native/thermal/thermal_exchange_core.hpp
  native/thermal/thermal_network.cpp
  ifc/CMakeLists.txt ifc/PanAIIfcDocumentConfig.cmake.in
  ifc/column.cpp ifc/document.cpp ifc/document.hpp ifc/main.cpp ifc/text.hpp
  ifc/check.cmake ifc/package-source.cmake
  ifc/tests/sdk-consumer/CMakeLists.txt ifc/tests/sdk-consumer/main.cpp
  include/panai/staged-file.hpp formats/fixtures/baseplate.ifc)
foreach(file IN LISTS files)
  if(NOT EXISTS "${root}/${file}" OR IS_SYMLINK "${root}/${file}")
    message(FATAL_ERROR "Missing or non-regular source: ${file}")
  endif()
endforeach()
execute_process(COMMAND "${CMAKE_COMMAND}" -E tar czf "${OUTPUT}" --format=gnutar ${files}
  WORKING_DIRECTORY "${root}" COMMAND_ERROR_IS_FATAL ANY)
file(SHA256 "${OUTPUT}" digest)
message(STATUS "Building SDK source SHA256: ${digest}")
