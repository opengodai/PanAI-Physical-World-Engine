cmake_minimum_required(VERSION 3.24)
project(PanAICivilBuildingPlatform VERSION 0.8.6 LANGUAGES NONE)
include(CTest)

# Deliberately include only the building-specific application projects.
# The root engine and the general application platform are not configured.
add_subdirectory("../building-model-tools" building-model-tools)
add_subdirectory("../building-hvac" building-hvac)
add_subdirectory("../building-energy" building-energy)

install(FILES README.md ../../LICENSE.md ../../THIRD_PARTY_NOTICES.md
  DESTINATION share/panai/civil-building-platform)
