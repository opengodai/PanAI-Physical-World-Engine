cmake_minimum_required(VERSION 3.24)
project(PanAIBuildingHVAC VERSION 0.8.6 LANGUAGES NONE)
include(CTest)
set(PANAI_HVAC_FIXTURE "${CMAKE_CURRENT_SOURCE_DIR}/../../physical-ai/building-heat-pump-example.json"
  CACHE FILEPATH "Existing civil building heat-pump example")
install(FILES building_heat_pump.py DESTINATION bin RENAME physical_ai_building_heat_pump.py
  COMPONENT BuildingHVAC)
install(FILES "${PANAI_HVAC_FIXTURE}" DESTINATION share/panai/examples COMPONENT BuildingHVAC)
install(FILES README.md ../../LICENSE.md ../../THIRD_PARTY_NOTICES.md
  DESTINATION share/panai/building-hvac COMPONENT BuildingHVAC)
if(BUILD_TESTING)
  find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
  add_test(NAME building-hvac-standalone
    COMMAND "${Python3_EXECUTABLE}" -I -S -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/check.py"
      "${CMAKE_CURRENT_SOURCE_DIR}/building_heat_pump.py" "${PANAI_HVAC_FIXTURE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/tests/legacy-reference.json")
endif()
