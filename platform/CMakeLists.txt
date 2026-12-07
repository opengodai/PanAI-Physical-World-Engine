find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
configure_file(app.py.in panai-platform @ONLY)
configure_file(world_store.py panai_world_store.py COPYONLY)
configure_file(../physical-ai/physical_state_contract.py panai_physical_state_contract.py COPYONLY)
if(BUILD_TESTING)
  find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
  add_test(NAME panai-world-physical-state COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../verification/check_world_physical_state.py"
    "${CMAKE_CURRENT_BINARY_DIR}")
endif()
configure_file(world_sessions.py panai_world_sessions.py COPYONLY)
configure_file(result_transfer.py panai_result_transfer.py COPYONLY)
configure_file(depth_policy.py panai_depth_policy.py COPYONLY)
configure_file(branch_search.py panai_branch_search.py COPYONLY)
configure_file(observation_replay.py panai_observation_replay.py COPYONLY)
configure_file(robust_forecast.py panai_robust_forecast.py COPYONLY)
configure_file(decision_search.py panai_decision_search.py COPYONLY)
configure_file(soft_field_probe.py panai_soft_field_probe.py COPYONLY)
configure_file(../physical-ai/coupling_runtime.py panai_coupling_runtime.py COPYONLY)
configure_file(../physical-ai/world.py panai_rigid_scene.py COPYONLY)
configure_file(../physical-ai/backends.json physical_ai_backends.json COPYONLY)
configure_file(../physical-ai/species.json physical_ai_species.json COPYONLY)
configure_file(../physical-ai/species_catalog.py physical_ai_species_catalog.py COPYONLY)
foreach(asset index.html app.js app.css gladiator.html gladiator.css gladiator.mjs vehicle-bump.json)
  configure_file("web/${asset}" "web/${asset}" COPYONLY)
endforeach()
file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-platform"
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
install(DIRECTORY web DESTINATION bin COMPONENT EngineRuntime)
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
