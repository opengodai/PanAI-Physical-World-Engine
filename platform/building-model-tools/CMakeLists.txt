cmake_minimum_required(VERSION 3.24)
project(PanAIBuildingModelTools VERSION 0.8.6 LANGUAGES NONE)
include(CTest)
set(PANAI_BUILDING_FIXTURE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../physical-ai" CACHE PATH
  "Location of the three existing building model fixtures")
set(_tools building_wall.py building_thermal_bridge.py building_energy_model.py)
set(_fixtures building-wall-example.json building-thermal-bridge-example.json building-energy-example.json)
install(FILES ${_tools} DESTINATION bin COMPONENT BuildingModelTools)
foreach(fixture IN LISTS _fixtures)
  install(FILES "${PANAI_BUILDING_FIXTURE_DIR}/${fixture}"
    DESTINATION share/panai/examples COMPONENT BuildingModelTools)
endforeach()
install(FILES ../../LICENSE.md ../../THIRD_PARTY_NOTICES.md README.md
  DESTINATION share/panai/building-model-tools COMPONENT BuildingModelTools)
if(BUILD_TESTING)
  find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
  add_test(NAME building-model-tools-standalone
    COMMAND "${Python3_EXECUTABLE}" -I -S -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/check.py"
      "${CMAKE_CURRENT_SOURCE_DIR}" "${PANAI_BUILDING_FIXTURE_DIR}")
endif()
