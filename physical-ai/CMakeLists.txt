cmake_minimum_required(VERSION 3.24)
find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
set(PANAI_PHYSICAL_AI_SOURCE_DIR "${PANAI_PLATFORM_SOURCE_DIR}/platform/physical-ai" CACHE PATH
  "Physical AI application source owned by PanAI-Physical-World-Platform")
if(NOT EXISTS "${PANAI_PHYSICAL_AI_SOURCE_DIR}/run.py.in")
  message(FATAL_ERROR "Set PANAI_PLATFORM_SOURCE_DIR to a Platform checkout")
endif()
file(GLOB _py "${PANAI_PHYSICAL_AI_SOURCE_DIR}/*.py")
foreach(f IN LISTS _py)
  get_filename_component(stem "${f}" NAME_WE)
  if(stem MATCHES "^building_(wall|thermal_bridge|energy_model|thermal|heat_pump)$")
    continue()
  endif()
  if(stem STREQUAL "check")
    continue()
  elseif(stem STREQUAL "interface_contract")
    set(out panai_interface_contract.py)
  else()
    set(out "physical_ai_${stem}.py")
  endif()
  configure_file("${f}" "${CMAKE_CURRENT_BINARY_DIR}/${out}" COPYONLY)
  list(APPEND _generated "${CMAKE_CURRENT_BINARY_DIR}/${out}")
endforeach()
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/building-model-tools/building_wall.py" "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_wall.py" COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/building-model-tools/building_thermal_bridge.py" "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_thermal_bridge.py" COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/building-model-tools/building_energy_model.py" "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_energy_model.py" COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/building-energy/building_thermal.py" "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_thermal.py" COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/building-hvac/building_heat_pump.py" "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_heat_pump.py" COPYONLY)
list(APPEND _generated "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_wall.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_thermal_bridge.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_energy_model.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_thermal.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_heat_pump.py")
foreach(alias IN ITEMS building_wall building_thermal_bridge building_energy_model building_thermal building_heat_pump)
  configure_file("${CMAKE_CURRENT_BINARY_DIR}/physical_ai_${alias}.py" "${CMAKE_CURRENT_BINARY_DIR}/${alias}.py" COPYONLY)
  list(APPEND _generated "${CMAKE_CURRENT_BINARY_DIR}/${alias}.py")
endforeach()
configure_file("${PANAI_PHYSICAL_AI_SOURCE_DIR}/backends.json" "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_backends.json" COPYONLY)
configure_file("${PANAI_PHYSICAL_AI_SOURCE_DIR}/species.json" "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_species.json" COPYONLY)
configure_file("${PANAI_PHYSICAL_AI_SOURCE_DIR}/myohub-elbow-assets.json" "${CMAKE_CURRENT_BINARY_DIR}/myohub-elbow-assets.json" COPYONLY)
configure_file("${PANAI_PHYSICAL_AI_SOURCE_DIR}/digital_input.sv" "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_digital_input.sv" COPYONLY)
configure_file("${PANAI_STATE_CONTRACT_FILE}" "${CMAKE_CURRENT_BINARY_DIR}/panai_physical_state_contract.py" COPYONLY)
list(APPEND _generated "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_backends.json"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_species.json"
  "${CMAKE_CURRENT_BINARY_DIR}/myohub-elbow-assets.json"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_digital_input.sv")
list(APPEND _generated "${CMAKE_CURRENT_BINARY_DIR}/panai_physical_state_contract.py")
configure_file("${PANAI_PHYSICAL_AI_SOURCE_DIR}/run.py.in" "${CMAKE_CURRENT_BINARY_DIR}/panai-physical-ai" @ONLY)
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-physical-ai"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
if(PANAI_INSTALL_APP_RUNTIME)
  install(PROGRAMS "${CMAKE_CURRENT_BINARY_DIR}/panai-physical-ai" DESTINATION bin COMPONENT EngineRuntime)
  install(FILES ${_generated} DESTINATION bin COMPONENT EngineRuntime)
endif()
file(GLOB _examples "${PANAI_PHYSICAL_AI_SOURCE_DIR}/*-example.json")
if(_examples AND PANAI_INSTALL_APP_RUNTIME)
  install(FILES ${_examples} DESTINATION share/panai/examples COMPONENT EngineRuntime)
endif()
install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/../LICENSE.md" "${CMAKE_CURRENT_SOURCE_DIR}/../THIRD_PARTY_NOTICES.md"
  DESTINATION share/panai/physical-ai COMPONENT EngineRuntime)
add_custom_target(panai-physical-ai-files
  COMMAND "${CMAKE_COMMAND}" -E copy_if_different
    "$<TARGET_FILE:PanAI::ThermalExchange>"
    "${CMAKE_CURRENT_BINARY_DIR}/$<TARGET_FILE_NAME:PanAI::ThermalExchange>"
  DEPENDS PanAI::ThermalExchange)
if(BUILD_TESTING)
  set(thermal_reference_options)
  if(PANAI_BUILD_THERMAL_CUDA)
    list(APPEND thermal_reference_options --cuda)
  endif()
  if(PANAI_BUILD_PLATFORM)
    list(APPEND thermal_reference_options --platform-dir "${CMAKE_BINARY_DIR}/platform")
  endif()
  add_test(NAME panai-thermal-exchange-reference COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/verification/check_thermal_exchange.py"
    "${CMAKE_CURRENT_BINARY_DIR}" ${thermal_reference_options})
  set_tests_properties(panai-thermal-exchange-reference PROPERTIES TIMEOUT 60)
  set(thermal_network_options)
  if(PANAI_BUILD_PLATFORM)
    list(APPEND thermal_network_options --platform-dir "${CMAKE_BINARY_DIR}/platform")
  endif()
  add_test(NAME panai-thermal-network-reference COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/verification/check_thermal_network.py"
    "${CMAKE_CURRENT_BINARY_DIR}" ${thermal_network_options})
  set_tests_properties(panai-thermal-network-reference PROPERTIES TIMEOUT 60)
  add_test(NAME panai-building-thermal-checkpoint COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/verification/check_building_thermal_checkpoint.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  set_tests_properties(panai-building-thermal-checkpoint PROPERTIES TIMEOUT 60)
  add_test(NAME panai-building-weather COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/verification/check_building_weather.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  set_tests_properties(panai-building-weather PROPERTIES TIMEOUT 60)
  add_test(NAME panai-building-wall COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/verification/check_building_wall.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  add_test(NAME panai-building-thermal-bridge COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/verification/check_building_thermal_bridge.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  add_test(NAME panai-building-energy-model COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/verification/check_building_energy_model.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  set_tests_properties(panai-building-wall panai-building-thermal-bridge
    panai-building-energy-model PROPERTIES TIMEOUT 60
    ENVIRONMENT "PANAI_PLATFORM_SOURCE_DIR=${PANAI_PLATFORM_SOURCE_DIR}")
  set(_building_hvac "${PANAI_PLATFORM_SOURCE_DIR}/platform/building-hvac")
  add_test(NAME panai-building-hvac-replay COMMAND "${Python3_EXECUTABLE}" -I -S -B
    "${_building_hvac}/tests/check.py"
    "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_heat_pump.py"
    "${PANAI_PHYSICAL_AI_SOURCE_DIR}/building-heat-pump-example.json"
    "${_building_hvac}/tests/legacy-reference.json")
  set_tests_properties(panai-building-hvac-replay PROPERTIES TIMEOUT 60)
  set(PANAI_BUILDING_ENERGY_TEST_PYTHON "" CACHE FILEPATH
    "Optional Python interpreter with civil building IFC/NumPy/Shapely regression dependencies")
  if(PANAI_BUILDING_ENERGY_TEST_PYTHON)
    set(_building_energy "${PANAI_PLATFORM_SOURCE_DIR}/platform/building-energy")
    add_test(NAME panai-building-ifc-preparation
      COMMAND "${PANAI_BUILDING_ENERGY_TEST_PYTHON}" -I -B "${_building_energy}/tests/check.py"
        "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_thermal.py"
        "${PANAI_PHYSICAL_AI_SOURCE_DIR}" "${_building_energy}/tests/legacy-reference.json")
    set_tests_properties(panai-building-ifc-preparation PROPERTIES TIMEOUT 60)
  endif()
endif()
set(PANAI_FSVOLLIB_INCLUDE_DIR "" CACHE PATH "Directory containing the pinned FSvolLib public headers")
set(PANAI_FSVOLLIB_LIBRARY "" CACHE FILEPATH "Pinned FSvolLib static library")
if(PANAI_FSVOLLIB_INCLUDE_DIR OR PANAI_FSVOLLIB_LIBRARY)
  if(NOT EXISTS "${PANAI_FSVOLLIB_INCLUDE_DIR}/VolumeLibrary.h" OR NOT EXISTS "${PANAI_FSVOLLIB_LIBRARY}")
    message(FATAL_ERROR "FSvolLib requires both its public headers and static library")
  endif()
  add_executable(panai-forest-stock-native forest-stock-native.cpp)
  target_include_directories(panai-forest-stock-native PRIVATE "${PANAI_FSVOLLIB_INCLUDE_DIR}")
  target_link_libraries(panai-forest-stock-native PRIVATE "${PANAI_FSVOLLIB_LIBRARY}")
  add_dependencies(panai-physical-ai-files panai-forest-stock-native)
  install(TARGETS panai-forest-stock-native RUNTIME DESTINATION bin COMPONENT EngineRuntime)
endif()
