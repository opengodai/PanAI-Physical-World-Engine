cmake_minimum_required(VERSION 3.24)
if(NOT DEFINED OUTPUT OR NOT IS_ABSOLUTE "${OUTPUT}" OR EXISTS "${OUTPUT}")
  message(FATAL_ERROR "Set OUTPUT to a new absolute archive path")
endif()
get_filename_component(root "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
# Explicit allowlist of the independent civil building application sources.
set(files
  LICENSE.md THIRD_PARTY_NOTICES.md
  platform/building-civil/CMakeLists.txt platform/building-civil/README.md
  platform/building-civil/package-source.cmake platform/building-civil/verify-delivery.sh
  platform/building-model-tools/CMakeLists.txt platform/building-model-tools/README.md
  platform/building-model-tools/package-source.cmake platform/building-model-tools/verify-delivery.sh
  platform/building-model-tools/building_wall.py
  platform/building-model-tools/building_thermal_bridge.py
  platform/building-model-tools/building_energy_model.py
  platform/building-model-tools/tests/check.py
  platform/building-hvac/CMakeLists.txt platform/building-hvac/README.md
  platform/building-hvac/package-source.cmake platform/building-hvac/verify-delivery.sh
  platform/building-hvac/building_heat_pump.py
  platform/building-hvac/tests/check.py platform/building-hvac/tests/legacy-reference.json
  platform/building-energy/CMakeLists.txt platform/building-energy/README.md
  platform/building-energy/package-source.cmake platform/building-energy/verify-delivery.sh
  platform/building-energy/building_thermal.py platform/building-energy/requirements-tested.txt
  platform/building-energy/tests/check.py platform/building-energy/tests/check-environment.py
  platform/building-energy/tests/check-native-energyplus.py
  platform/building-energy/tests/legacy-reference.json
  physical-ai/building-wall-example.json physical-ai/building-thermal-bridge-example.json
  physical-ai/building-energy-example.json
  physical-ai/building-thermal-example.ifc physical-ai/building-window-example.ifc
  physical-ai/building-thermal-registry.json physical-ai/building-thermal-example.json
  physical-ai/building-window-example.json physical-ai/building-operations-example.json
  physical-ai/building-heat-pump-example.json physical-ai/building-annual-example.json)
foreach(file IN LISTS files)
  if(NOT EXISTS "${root}/${file}" OR IS_SYMLINK "${root}/${file}" OR IS_DIRECTORY "${root}/${file}")
    message(FATAL_ERROR "Missing or non-regular source: ${file}")
  endif()
endforeach()
execute_process(COMMAND "${CMAKE_COMMAND}" -E tar czf "${OUTPUT}" --format=gnutar ${files}
  WORKING_DIRECTORY "${root}" COMMAND_ERROR_IS_FATAL ANY)
file(SHA256 "${OUTPUT}" digest)
message(STATUS "Civil building application source SHA256: ${digest}")
