find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/app.py.in" panai-platform @ONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/world_store.py" panai_world_store.py COPYONLY)
configure_file("${PANAI_STATE_CONTRACT_FILE}" panai_physical_state_contract.py COPYONLY)
if(BUILD_TESTING)
  find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
  add_test(NAME panai-world-physical-state COMMAND "${Python3_EXECUTABLE}"
    "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/verification/check_world_physical_state.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
endif()
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/world_sessions.py" panai_world_sessions.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/result_transfer.py" panai_result_transfer.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/depth_policy.py" panai_depth_policy.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/branch_search.py" panai_branch_search.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/observation_replay.py" panai_observation_replay.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/robust_forecast.py" panai_robust_forecast.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/decision_search.py" panai_decision_search.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/soft_field_probe.py" panai_soft_field_probe.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/physical-ai/coupling_runtime.py" panai_coupling_runtime.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/physical-ai/world.py" panai_rigid_scene.py COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/physical-ai/backends.json" physical_ai_backends.json COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/physical-ai/species.json" physical_ai_species.json COPYONLY)
configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/physical-ai/species_catalog.py" physical_ai_species_catalog.py COPYONLY)
set(PANAI_WORKBENCH_WEB_DIR "${PANAI_PLATFORM_SOURCE_DIR}/platform/workbench/web" CACHE PATH
  "Workbench asset directory from the source tree or installed PanAI-Physical-World-Platform")
set(_panai_workbench_assets index.html app.js app.css gladiator.html gladiator.css gladiator.mjs vehicle-bump.json)
foreach(asset IN LISTS _panai_workbench_assets)
  configure_file("${PANAI_WORKBENCH_WEB_DIR}/${asset}" "web/${asset}" COPYONLY)
  if(PANAI_INSTALL_APP_RUNTIME)
    install(FILES "${CMAKE_CURRENT_BINARY_DIR}/web/${asset}" DESTINATION bin/web COMPONENT EngineRuntime)
  endif()
endforeach()
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-platform"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
if(PANAI_INSTALL_APP_RUNTIME)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_backends.json"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_species.json"
  "${CMAKE_CURRENT_BINARY_DIR}/physical_ai_species_catalog.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_world_store.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_physical_state_contract.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_world_sessions.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_result_transfer.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_depth_policy.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_branch_search.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_observation_replay.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_robust_forecast.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_decision_search.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_coupling_runtime.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_rigid_scene.py"
  "${CMAKE_CURRENT_BINARY_DIR}/panai_soft_field_probe.py" DESTINATION bin COMPONENT EngineRuntime)
endif()
