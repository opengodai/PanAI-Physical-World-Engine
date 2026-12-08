cmake_minimum_required(VERSION 3.24)
if(NOT DEFINED OUTPUT OR NOT IS_ABSOLUTE "${OUTPUT}" OR EXISTS "${OUTPUT}")
  message(FATAL_ERROR "Set OUTPUT to a new absolute archive path")
endif()
get_filename_component(root "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
set(files
  LICENSE.md THIRD_PARTY_NOTICES.md
  platform/building-model-tools/CMakeLists.txt
  platform/building-model-tools/README.md
  platform/building-model-tools/package-source.cmake
  platform/building-model-tools/verify-delivery.sh
  platform/building-model-tools/building_wall.py
  platform/building-model-tools/building_thermal_bridge.py
  platform/building-model-tools/building_energy_model.py
  platform/building-model-tools/tests/check.py
  physical-ai/building-wall-example.json
  physical-ai/building-thermal-bridge-example.json
  physical-ai/building-energy-example.json)
foreach(file IN LISTS files)
  if(NOT EXISTS "${root}/${file}" OR IS_SYMLINK "${root}/${file}")
    message(FATAL_ERROR "Missing or non-regular source: ${file}")
  endif()
endforeach()
execute_process(COMMAND "${CMAKE_COMMAND}" -E tar czf "${OUTPUT}" --format=gnutar ${files}
  WORKING_DIRECTORY "${root}" COMMAND_ERROR_IS_FATAL ANY)
file(SHA256 "${OUTPUT}" digest)
message(STATUS "Building model tools source SHA256: ${digest}")
