cmake_minimum_required(VERSION 3.24)
if(NOT DEFINED OUTPUT OR NOT IS_ABSOLUTE "${OUTPUT}" OR EXISTS "${OUTPUT}")
  message(FATAL_ERROR "Set OUTPUT to a new absolute archive path")
endif()
get_filename_component(root "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
set(files
  LICENSE.md THIRD_PARTY_NOTICES.md
  platform/building-energy/CMakeLists.txt
  platform/building-energy/README.md
  platform/building-energy/building_thermal.py
  platform/building-energy/requirements-tested.txt
  platform/building-energy/package-source.cmake
  platform/building-energy/verify-delivery.sh
  platform/building-energy/tests/check.py
  platform/building-energy/tests/check-native-energyplus.py
  platform/building-energy/tests/check-environment.py
  platform/building-energy/tests/legacy-reference.json
  platform/building-hvac/building_heat_pump.py
  physical-ai/building-thermal-example.ifc
  physical-ai/building-window-example.ifc
  physical-ai/building-thermal-registry.json
  physical-ai/building-thermal-example.json
  physical-ai/building-window-example.json
  physical-ai/building-operations-example.json
  physical-ai/building-heat-pump-example.json
  physical-ai/building-annual-example.json)
foreach(file IN LISTS files)
  if(NOT EXISTS "${root}/${file}" OR IS_SYMLINK "${root}/${file}" OR IS_DIRECTORY "${root}/${file}")
    message(FATAL_ERROR "Missing or non-regular source: ${file}")
  endif()
endforeach()
execute_process(COMMAND "${CMAKE_COMMAND}" -E tar czf "${OUTPUT}" --format=gnutar ${files}
  WORKING_DIRECTORY "${root}" COMMAND_ERROR_IS_FATAL ANY)
file(SHA256 "${OUTPUT}" digest)
message(STATUS "Building energy source SHA256: ${digest}")
