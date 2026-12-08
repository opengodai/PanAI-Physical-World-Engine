cmake_minimum_required(VERSION 3.24)
if(NOT DEFINED OUTPUT OR NOT IS_ABSOLUTE "${OUTPUT}" OR EXISTS "${OUTPUT}")
  message(FATAL_ERROR "Set OUTPUT to a new absolute archive path")
endif()
get_filename_component(root "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
set(files
  LICENSE.md THIRD_PARTY_NOTICES.md
  platform/building-hvac/CMakeLists.txt
  platform/building-hvac/README.md
  platform/building-hvac/building_heat_pump.py
  platform/building-hvac/package-source.cmake
  platform/building-hvac/verify-delivery.sh
  platform/building-hvac/tests/check.py
  platform/building-hvac/tests/legacy-reference.json
  physical-ai/building-heat-pump-example.json)
foreach(file IN LISTS files)
  if(NOT EXISTS "${root}/${file}" OR IS_SYMLINK "${root}/${file}")
    message(FATAL_ERROR "Missing or non-regular source: ${file}")
  endif()
endforeach()
execute_process(COMMAND "${CMAKE_COMMAND}" -E tar czf "${OUTPUT}" --format=gnutar ${files}
  WORKING_DIRECTORY "${root}" COMMAND_ERROR_IS_FATAL ANY)
file(SHA256 "${OUTPUT}" digest)
message(STATUS "Building HVAC source SHA256: ${digest}")
