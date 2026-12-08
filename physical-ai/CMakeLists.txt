option(PANAI_VERIFY_PLATFORM_APPLICATIONS "Check the verified civil application source lock" ON)
if(PANAI_VERIFY_PLATFORM_APPLICATIONS)
  include("${CMAKE_CURRENT_LIST_DIR}/../cmake/VerifyPlatformApplications.cmake")
  panai_verify_platform_applications("${PANAI_PLATFORM_SOURCE_DIR}")
endif()
find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
configure_file(run.py.in panai-physical-ai @ONLY)
configure_file(tasks.py physical_ai_tasks.py COPYONLY)
configure_file(world.py physical_ai_world.py COPYONLY)
configure_file(newton_batch.py physical_ai_newton_batch.py COPYONLY)
configure_file(gazebo_world.py physical_ai_gazebo_world.py COPYONLY)
configure_file(gazebo_mesh.py physical_ai_gazebo_mesh.py COPYONLY)
configure_file(gazebo_session.py physical_ai_gazebo_session.py COPYONLY)
configure_file(usd_physics.py physical_ai_usd_physics.py COPYONLY)
configure_file(gaussian_observation.py physical_ai_gaussian_observation.py COPYONLY)
configure_file(gazebo_imu.py physical_ai_gazebo_imu.py COPYONLY)
configure_file(carla_vehicle.py physical_ai_carla_vehicle.py COPYONLY)
configure_file(lidar_odometry.py physical_ai_lidar_odometry.py COPYONLY)
configure_file(lidar_map.py physical_ai_lidar_map.py COPYONLY)
configure_file(marsim_scan.py physical_ai_marsim_scan.py COPYONLY)
configure_file(balm_refine.py physical_ai_balm_refine.py COPYONLY)
configure_file(fast_livo2.py physical_ai_fast_livo2.py COPYONLY)
configure_file(immesh.py physical_ai_immesh.py COPYONLY)
configure_file(../scripts/marsim-ros-scan.py panai-marsim-ros-scan COPYONLY)
configure_file(../scripts/fast-livo2-ros.py panai-fast-livo2-ros COPYONLY)
configure_file(../scripts/marsim-container.sh panai-marsim-container COPYONLY
  FILE_PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
configure_file(../scripts/balm-container.sh panai-balm-container COPYONLY
  FILE_PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
configure_file(../scripts/fast-livo2-container.sh panai-fast-livo2-container COPYONLY
  FILE_PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
configure_file(../scripts/immesh-container.sh panai-immesh-container COPYONLY
  FILE_PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
install(PROGRAMS "${CMAKE_CURRENT_BINARY_DIR}/panai-marsim-ros-scan"
                 "${CMAKE_CURRENT_BINARY_DIR}/panai-marsim-container"
                 "${CMAKE_CURRENT_BINARY_DIR}/panai-balm-container"
                 "${CMAKE_CURRENT_BINARY_DIR}/panai-fast-livo2-ros"
                 "${CMAKE_CURRENT_BINARY_DIR}/panai-fast-livo2-container"
                 "${CMAKE_CURRENT_BINARY_DIR}/panai-immesh-container"
  DESTINATION bin COMPONENT EngineRuntime)
configure_file(moose_heat.py physical_ai_moose_heat.py COPYONLY)
configure_file(code_aster_heat.py physical_ai_code_aster_heat.py COPYONLY)
configure_file(code_aster_structure.py physical_ai_code_aster_structure.py COPYONLY)
configure_file(ifc_aster_beam.py physical_ai_ifc_aster_beam.py COPYONLY)
configure_file(cosmos3.py physical_ai_cosmos3.py COPYONLY)
configure_file(fmi.py physical_ai_fmi.py COPYONLY)
configure_file(fmi_tank.py physical_ai_fmi_tank.py COPYONLY)
configure_file(coupling_runtime.py physical_ai_coupling_runtime.py COPYONLY)
configure_file(coupled_world.py physical_ai_coupled_world.py COPYONLY)
configure_file(coupled_power.py physical_ai_coupled_power.py COPYONLY)
configure_file(coupling_process.py physical_ai_coupling_process.py COPYONLY)
configure_file(traffic.py physical_ai_sumo.py COPYONLY)
configure_file(stormwater.py physical_ai_stormwater.py COPYONLY)
configure_file(surface_flood.py physical_ai_surface_flood.py COPYONLY)
configure_file(dem_terrain.py physical_ai_dem_terrain.py COPYONLY)
configure_file(vehicle_energy.py physical_ai_vehicle_energy.py COPYONLY)
configure_file(ev_charging.py physical_ai_ev_charging.py COPYONLY)
configure_file(rail.py physical_ai_rail.py COPYONLY)
configure_file(marine_voyage.py physical_ai_marine_voyage.py COPYONLY)
configure_file(port_tide.py physical_ai_port_tide.py COPYONLY)
configure_file(coastal_wave.py physical_ai_coastal_wave.py COPYONLY)
configure_file(shore_power.py physical_ai_shore_power.py COPYONLY)
configure_file(quay_crane.py physical_ai_quay_crane.py COPYONLY)
configure_file(flight.py physical_ai_flight.py COPYONLY)
configure_file(orbit.py physical_ai_orbit.py COPYONLY)
configure_file(spacecraft_thermal.py physical_ai_spacecraft_thermal.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/building-energy/building_thermal.py"
  physical_ai_building_thermal.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/building-hvac/building_heat_pump.py"
  physical_ai_building_heat_pump.py COPYONLY)
configure_file(power_grid.py physical_ai_power_grid.py COPYONLY)
foreach(module solar_pv wind_power renewable_validation)
  configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/renewable-generation/${module}.py"
    "physical_ai_${module}.py" COPYONLY)
endforeach()
configure_file(power_grid_ac.py physical_ai_power_grid_ac.py COPYONLY)
configure_file(heat_exchanger.py physical_ai_heat_exchanger.py COPYONLY)
configure_file(hydraulic_heat.py physical_ai_hydraulic_heat.py COPYONLY)
configure_file(thermal_buffer.py physical_ai_thermal_buffer.py COPYONLY)
configure_file(auxiliary_heat.py physical_ai_auxiliary_heat.py COPYONLY)
configure_file(thermal_exchange_native.py physical_ai_thermal_exchange_native.py COPYONLY)
configure_file("${PANAI_STATE_CONTRACT_FILE}" panai_physical_state_contract.py COPYONLY)
configure_file(thermal_network.py physical_ai_thermal_network.py COPYONLY)
configure_file(fluid_manifold.py physical_ai_fluid_manifold.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/garment-processing/textile_drying.py" physical_ai_textile_drying.py COPYONLY)
configure_file(cloth.py physical_ai_cloth.py COPYONLY)
configure_file(garment.py physical_ai_garment.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/garment-processing/garment_inspection.py" physical_ai_garment_inspection.py COPYONLY)
set(PANAI_PLATFORM_GARMENT_REVISION "${PANAI_PLATFORM_SOURCE_DIR}/platform/garment-revision/garment_revision.py"
  CACHE FILEPATH "Garment revision report module from Platform or the legacy source tree")
if(PANAI_VERIFY_PLATFORM_APPLICATIONS)
  file(SHA256 "${PANAI_PLATFORM_GARMENT_REVISION}" _actual_revision)
  file(SHA256 "${PANAI_PLATFORM_SOURCE_DIR}/platform/garment-revision/garment_revision.py" _locked_revision)
  if(NOT _actual_revision STREQUAL _locked_revision)
    message(FATAL_ERROR "Garment revision override differs from the verified Platform source")
  endif()
endif()
configure_file("${PANAI_PLATFORM_GARMENT_REVISION}" physical_ai_garment_revision.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/garment-processing/garment_pattern.py" physical_ai_garment_pattern.py COPYONLY)
configure_file(myohub_elbow.py physical_ai_myohub_elbow.py COPYONLY)
configure_file(soft_indentation.py physical_ai_soft_indentation.py COPYONLY)
configure_file(sofa_elasticity.py physical_ai_sofa_elasticity.py COPYONLY)
configure_file(myohub-elbow-assets.json myohub-elbow-assets.json COPYONLY)
configure_file(cold_storage.py physical_ai_cold_storage.py COPYONLY)
configure_file(food_thermal.py physical_ai_food_thermal.py COPYONLY)
configure_file(milling_energy.py physical_ai_milling_energy.py COPYONLY)
configure_file(mineral_processing.py physical_ai_mineral_processing.py COPYONLY)
configure_file(groundwater.py physical_ai_groundwater.py COPYONLY)
configure_file(groundwater_fno.py physical_ai_groundwater_fno.py COPYONLY)
configure_file(field_admission.py physical_ai_field_admission.py COPYONLY)
configure_file(interface_contract.py panai_interface_contract.py COPYONLY)
configure_file(borehole_geology.py physical_ai_borehole_geology.py COPYONLY)
configure_file(circuit.py physical_ai_circuit.py COPYONLY)
configure_file(board_thermal.py physical_ai_board_thermal.py COPYONLY)
configure_file(digital_input.py physical_ai_digital_input.py COPYONLY)
configure_file(digital_input.sv physical_ai_digital_input.sv COPYONLY)
configure_file(station_crowd.py physical_ai_station_crowd.py COPYONLY)
configure_file(crop.py physical_ai_crop.py COPYONLY)
configure_file(irrigation_search.py physical_ai_irrigation_search.py COPYONLY)
configure_file(weather.py physical_ai_weather.py COPYONLY)
configure_file(operations.py physical_ai_operations.py COPYONLY)
configure_file(water.py physical_ai_water.py COPYONLY)
configure_file(cohort.py physical_ai_cohort.py COPYONLY)
configure_file(forest_stock.py physical_ai_forest_stock.py COPYONLY)
configure_file(sawmill.py physical_ai_sawmill.py COPYONLY)
configure_file(wood_kiln.py physical_ai_wood_kiln.py COPYONLY)
configure_file(orchard.py physical_ai_orchard.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/orchard-water/orchard_water.py" physical_ai_orchard_water.py COPYONLY)
configure_file(barn_climate.py physical_ai_barn_climate.py COPYONLY)
configure_file(mushroom_room.py physical_ai_mushroom_room.py COPYONLY)
configure_file(tank_loop.py physical_ai_tank_loop.py COPYONLY)
configure_file(hydraulic_network.py physical_ai_hydraulic_network.py COPYONLY)
configure_file(water_world.py physical_ai_water_world.py COPYONLY)
configure_file(water_world_search.py physical_ai_water_world_search.py COPYONLY)
configure_file(battery.py physical_ai_battery.py COPYONLY)
configure_file(battery_sizing.py physical_ai_battery_sizing.py COPYONLY)
configure_file(powered_water.py physical_ai_powered_water.py COPYONLY)
configure_file(alloy.py physical_ai_alloy.py COPYONLY)
configure_file(species.json physical_ai_species.json COPYONLY)
configure_file(species_catalog.py physical_ai_species_catalog.py COPYONLY)
configure_file(backends.json physical_ai_backends.json COPYONLY)
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-physical-ai"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
# Keep the historical module-adjacent library path used by the Python
# runtime and regression scripts. The runtime consumes the native target.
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
    "${CMAKE_CURRENT_SOURCE_DIR}/../verification/check_thermal_exchange.py"
    "${CMAKE_CURRENT_BINARY_DIR}" ${thermal_reference_options})
  set_tests_properties(panai-thermal-exchange-reference PROPERTIES TIMEOUT 60)
  set(thermal_network_options)
  if(PANAI_BUILD_PLATFORM)
    list(APPEND thermal_network_options --platform-dir "${CMAKE_BINARY_DIR}/platform")
  endif()
  add_test(NAME panai-thermal-network-reference COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../verification/check_thermal_network.py"
    "${CMAKE_CURRENT_BINARY_DIR}" ${thermal_network_options})
  set_tests_properties(panai-thermal-network-reference PROPERTIES TIMEOUT 60)
  add_test(NAME panai-building-thermal-checkpoint COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../verification/check_building_thermal_checkpoint.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  set_tests_properties(panai-building-thermal-checkpoint PROPERTIES TIMEOUT 60)
  add_test(NAME panai-building-weather COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../verification/check_building_weather.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  set_tests_properties(panai-building-weather PROPERTIES TIMEOUT 60)
  add_test(NAME panai-building-wall COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../verification/check_building_wall.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  set_tests_properties(panai-building-wall PROPERTIES TIMEOUT 60)
  add_test(NAME panai-building-thermal-bridge COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../verification/check_building_thermal_bridge.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  set_tests_properties(panai-building-thermal-bridge PROPERTIES TIMEOUT 60)
  add_test(NAME panai-building-energy-model COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../verification/check_building_energy_model.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
  set_tests_properties(panai-building-energy-model PROPERTIES TIMEOUT 60)
  set_tests_properties(panai-building-wall panai-building-thermal-bridge
    panai-building-energy-model PROPERTIES
    ENVIRONMENT "PANAI_PLATFORM_SOURCE_DIR=${PANAI_PLATFORM_SOURCE_DIR}")
  set(_building_hvac "${PANAI_PLATFORM_SOURCE_DIR}/platform/building-hvac")
  add_test(NAME panai-building-hvac-replay COMMAND "${Python3_EXECUTABLE}" -I -S -B
    "${_building_hvac}/tests/check.py"
    "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_heat_pump.py"
    "${CMAKE_CURRENT_SOURCE_DIR}/building-heat-pump-example.json"
    "${_building_hvac}/tests/legacy-reference.json")
  set_tests_properties(panai-building-hvac-replay PROPERTIES TIMEOUT 60)
  set(PANAI_BUILDING_ENERGY_TEST_PYTHON "" CACHE FILEPATH
    "Optional Python interpreter with civil building IFC/NumPy/Shapely regression dependencies")
  if(PANAI_BUILDING_ENERGY_TEST_PYTHON)
    set(_building_energy "${PANAI_PLATFORM_SOURCE_DIR}/platform/building-energy")
    add_test(NAME panai-building-ifc-preparation
      COMMAND "${PANAI_BUILDING_ENERGY_TEST_PYTHON}" -I -B "${_building_energy}/tests/check.py"
        "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_thermal.py"
        "${CMAKE_CURRENT_SOURCE_DIR}" "${_building_energy}/tests/legacy-reference.json")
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
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_tasks.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_world.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_newton_batch.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_gazebo_world.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_gazebo_mesh.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_gazebo_session.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_usd_physics.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_gaussian_observation.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_gazebo_imu.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_carla_vehicle.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_lidar_odometry.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_lidar_map.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_marsim_scan.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_balm_refine.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_fast_livo2.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_immesh.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_moose_heat.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_code_aster_heat.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_code_aster_structure.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_ifc_aster_beam.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_cosmos3.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_fmi.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_fmi_tank.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_coupling_runtime.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_coupled_world.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_coupled_power.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_coupling_process.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_sumo.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_stormwater.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_surface_flood.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_dem_terrain.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_vehicle_energy.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_ev_charging.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_rail.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_marine_voyage.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_port_tide.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_coastal_wave.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_shore_power.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_quay_crane.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_flight.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_orbit.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_spacecraft_thermal.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_thermal.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_building_heat_pump.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_power_grid.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_solar_pv.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_wind_power.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_renewable_validation.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_power_grid_ac.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_heat_exchanger.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_hydraulic_heat.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_thermal_buffer.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_auxiliary_heat.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_thermal_exchange_native.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_physical_state_contract.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_thermal_network.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_fluid_manifold.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_textile_drying.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_cloth.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_garment.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_garment_inspection.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_garment_revision.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_garment_pattern.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_myohub_elbow.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_soft_indentation.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_sofa_elasticity.py"
  "${CMAKE_CURRENT_BINARY_DIR}/myohub-elbow-assets.json"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_cold_storage.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_food_thermal.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_milling_energy.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_mineral_processing.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_groundwater.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_groundwater_fno.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_field_admission.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_interface_contract.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_borehole_geology.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_circuit.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_board_thermal.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_digital_input.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_digital_input.sv"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_station_crowd.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_crop.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_irrigation_search.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_weather.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_operations.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_water.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_cohort.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_forest_stock.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_sawmill.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_wood_kiln.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_orchard.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_orchard_water.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_barn_climate.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_mushroom_room.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_tank_loop.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_hydraulic_network.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_water_world.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_water_world_search.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_battery.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_battery_sizing.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_powered_water.py"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_alloy.py" DESTINATION bin COMPONENT EngineRuntime)
set(_building_model_tools "${PANAI_PLATFORM_SOURCE_DIR}/platform/building-model-tools")
install(FILES "${_building_model_tools}/building_wall.py"
  "${_building_model_tools}/building_thermal_bridge.py"
  "${_building_model_tools}/building_energy_model.py"
  DESTINATION bin COMPONENT EngineRuntime)
install(FILES building-wall-example.json building-thermal-bridge-example.json building-energy-example.json
  DESTINATION share/panai/examples COMPONENT EngineRuntime)
if(NOT PANAI_BUILD_PLATFORM)
  install(FILES "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_backends.json"
    "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_species.json"
    "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_species_catalog.py" DESTINATION bin COMPONENT EngineRuntime)
endif()
