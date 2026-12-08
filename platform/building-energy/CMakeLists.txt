cmake_minimum_required(VERSION 3.24)
project(PanAIBuildingEnergy VERSION 0.8.7 LANGUAGES NONE)
include(CTest)
set(PANAI_BUILDING_ENERGY_FIXTURE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../physical-ai" CACHE PATH
  "Existing civil building IFC and design-day fixtures")
install(FILES building_thermal.py DESTINATION bin RENAME physical_ai_building_thermal.py
  COMPONENT BuildingEnergy)
install(FILES ../building-hvac/building_heat_pump.py DESTINATION bin RENAME physical_ai_building_heat_pump.py
  COMPONENT BuildingEnergy)
set(_fixtures
  building-thermal-example.ifc building-window-example.ifc building-thermal-registry.json
  building-thermal-example.json building-window-example.json
  building-operations-example.json building-heat-pump-example.json building-annual-example.json)
foreach(fixture IN LISTS _fixtures)
  install(FILES "${PANAI_BUILDING_ENERGY_FIXTURE_DIR}/${fixture}"
    DESTINATION share/panai/examples COMPONENT BuildingEnergy)
endforeach()
install(FILES README.md requirements-tested.txt ../../LICENSE.md ../../THIRD_PARTY_NOTICES.md
  DESTINATION share/panai/building-energy COMPONENT BuildingEnergy)
if(BUILD_TESTING)
  find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
  add_test(NAME building-energy-tested-dependencies
    COMMAND "${Python3_EXECUTABLE}" -I -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/check-environment.py"
      "${CMAKE_CURRENT_SOURCE_DIR}/requirements-tested.txt")
  add_test(NAME building-energy-ifc-preparation
    COMMAND "${Python3_EXECUTABLE}" -I -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/check.py"
      "${CMAKE_CURRENT_SOURCE_DIR}/building_thermal.py"
      "${PANAI_BUILDING_ENERGY_FIXTURE_DIR}"
      "${CMAKE_CURRENT_SOURCE_DIR}/tests/legacy-reference.json")
  set_tests_properties(building-energy-ifc-preparation PROPERTIES TIMEOUT 60
    DEPENDS building-energy-tested-dependencies)
endif()
