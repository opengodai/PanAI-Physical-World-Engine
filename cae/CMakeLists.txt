find_package(MFEM 4.10 CONFIG REQUIRED)
add_executable(panai-elasticity solve.cpp)
target_link_libraries(panai-elasticity PRIVATE mfem)
target_include_directories(panai-elasticity PRIVATE "${PROJECT_SOURCE_DIR}/include")
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  add_executable(panai-advanced-cae advanced/main.cpp advanced/case.cpp advanced/fem.cpp
    advanced/solid.cpp advanced/contact.cpp advanced/dynamics.cpp advanced/fatigue.cpp
    advanced/fracture.cpp advanced/thermal.cpp advanced/checkpoint.cpp advanced/probe.cpp advanced/thermal-load.cpp)
  target_link_libraries(panai-advanced-cae PRIVATE mfem)
  install(FILES advanced/README.md advanced/tension.case
    DESTINATION share/panai/cae/advanced COMPONENT EngineRuntime)
  if(PANAI_INSTALL_APP_RUNTIME)
    install(FILES ${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/check_fsi.py
      ${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/check.py
      ${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/ifc_i_beam.py
      ${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/ifc_floor_grillage.py
      DESTINATION share/panai/cae/advanced COMPONENT EngineRuntime)
  endif()
  install(FILES bar.mesh DESTINATION share/panai/cae COMPONENT EngineRuntime)
  find_package(OpenMP QUIET COMPONENTS CXX)
  if(OpenMP_CXX_FOUND)
    target_link_libraries(panai-advanced-cae PRIVATE OpenMP::OpenMP_CXX)
  endif()
  target_include_directories(panai-advanced-cae PRIVATE "${PROJECT_SOURCE_DIR}/include")
  set(PANAI_OPENFOAM_BIN "" CACHE PATH "OpenFOAM Foundation 13 binary directory")
  if(EXISTS "${PANAI_OPENFOAM_BIN}/foamRun" AND EXISTS "${PANAI_OPENFOAM_BIN}/gmshToFoam" AND EXISTS "${PANAI_OPENFOAM_BIN}/checkMesh")
    find_package(Python3 3.11 COMPONENTS Interpreter REQUIRED)
    configure_file(advanced/fsi.py.in panai-fluid-structure @ONLY)
    file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/panai-fluid-structure"
      PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
    configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/fsi_foam.py panai_fsi_foam.py COPYONLY)
    configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/fsi_mapping.py panai_fsi_mapping.py COPYONLY)
    configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/fsi_precice.py panai_fsi_precice.py COPYONLY)
    configure_file("${PANAI_PLATFORM_SOURCE_DIR}/platform/physical-ai/interface_contract.py" panai_interface_contract.py COPYONLY)
    configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/casting/foam_state.py panai_foam_lists.py COPYONLY)
    configure_file(${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/foam_runtime.py panai_foam_runtime.py COPYONLY)
    if(PANAI_INSTALL_APP_RUNTIME)
      foreach(module panai_fsi_foam.py panai_fsi_mapping.py panai_fsi_precice.py panai_foam_lists.py panai_foam_runtime.py)
        install(FILES "${CMAKE_CURRENT_BINARY_DIR}/${module}" DESTINATION bin COMPONENT EngineRuntime)
      endforeach()
    endif()
    if(NOT PANAI_BUILD_PHYSICAL_AI AND PANAI_INSTALL_APP_RUNTIME)
      install(FILES "${CMAKE_CURRENT_BINARY_DIR}/panai_interface_contract.py" DESTINATION bin COMPONENT EngineRuntime)
    endif()
    set(PANAI_HAS_FSI ON PARENT_SCOPE)
    if(BUILD_TESTING)
      add_test(NAME panai-advanced-fluid-structure COMMAND "${Python3_EXECUTABLE}"
        "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/check_fsi.py" "$<TARGET_FILE:panai-physical-world-engine>")
      set_tests_properties(panai-advanced-fluid-structure PROPERTIES TIMEOUT 250)
      option(PANAI_TEST_FSI_PRECICE "Run native preCICE FSI (requires local sockets and PANAI_PRECICE_LIBRARY)" OFF)
      if(PANAI_TEST_FSI_PRECICE)
        add_test(NAME panai-advanced-fluid-structure-precice COMMAND "${Python3_EXECUTABLE}"
          "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/check_fsi.py" "$<TARGET_FILE:panai-physical-world-engine>" --precice)
        set_tests_properties(panai-advanced-fluid-structure-precice PROPERTIES TIMEOUT 250)
      endif()
    endif()
  endif()
  add_executable(panai-casting-thermal casting-thermal.cpp)
  target_include_directories(panai-casting-thermal PRIVATE "${PROJECT_SOURCE_DIR}/include")
  target_link_libraries(panai-casting-thermal PRIVATE mfem)
  if(TARGET panai-casting-cuda)
    target_compile_definitions(panai-casting-thermal PRIVATE PANAI_CASTING_HAS_CUDA)
    target_link_libraries(panai-casting-thermal PRIVATE panai-casting-cuda)
  endif()
  add_executable(panai-casting-calibrate casting-calibrate.cpp)
  target_include_directories(panai-casting-calibrate PRIVATE "${PROJECT_SOURCE_DIR}/include")
  target_link_libraries(panai-casting-calibrate PRIVATE mfem)
  if(BUILD_TESTING)
    find_package(Python3 COMPONENTS Interpreter REQUIRED)
    foreach(mode nonlinear contact structural-dynamics fatigue fracture multiphysics field-probe thermal-load)
      add_test(NAME panai-advanced-${mode} COMMAND "${Python3_EXECUTABLE}"
        "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/check.py" "$<TARGET_FILE:panai-physical-world-engine>" "${mode}")
      set_tests_properties(panai-advanced-${mode} PROPERTIES TIMEOUT 180)
    endforeach()
    if(OpenMP_CXX_FOUND)
      add_test(NAME panai-advanced-openmp COMMAND "${Python3_EXECUTABLE}"
        "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/check_parallel.py" "$<TARGET_FILE:panai-physical-world-engine>")
      set_tests_properties(panai-advanced-openmp PROPERTIES TIMEOUT 180)
    endif()
    option(PANAI_TEST_PLATFORM_HTTP "Run the local HTTP workflow with native CAE artifacts" OFF)
    if(PANAI_BUILD_PLATFORM AND PANAI_TEST_PLATFORM_HTTP)
      add_test(NAME panai-advanced-workflow-http COMMAND "${Python3_EXECUTABLE}"
        "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/check_service.py" "$<TARGET_FILE:panai-physical-world-engine>")
      set_tests_properties(panai-advanced-workflow-http PROPERTIES TIMEOUT 45)
      if(EXISTS "${PANAI_PLAYWRIGHT_MODULE}" AND EXISTS "${PANAI_CHROMIUM_EXECUTABLE}")
        find_program(PANAI_NODE_EXECUTABLE node REQUIRED)
        add_test(NAME panai-advanced-workbench-browser COMMAND "${Python3_EXECUTABLE}"
          "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/advanced/check_service.py" "$<TARGET_FILE:panai-physical-world-engine>"
          "${PANAI_NODE_EXECUTABLE}" "${PANAI_PLAYWRIGHT_MODULE}" "${PANAI_CHROMIUM_EXECUTABLE}")
        set_tests_properties(panai-advanced-workbench-browser PROPERTIES TIMEOUT 75)
      endif()
    endif()
    add_test(NAME panai-casting-enthalpy COMMAND "${Python3_EXECUTABLE}"
      "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/check-thermal.py" "$<TARGET_FILE:panai-casting-thermal>"
      "${CMAKE_CURRENT_SOURCE_DIR}/bar.mesh")
    add_test(NAME panai-casting-calibration COMMAND "${Python3_EXECUTABLE}"
      "${PANAI_PLATFORM_SOURCE_DIR}/platform/engine-tooling/cae/check-calibration.py" "$<TARGET_FILE:panai-casting-calibrate>"
      "${CMAKE_CURRENT_SOURCE_DIR}/bar.mesh")
  endif()
endif()
if(BUILD_TESTING)
  add_test(NAME panai-elasticity-cpu COMMAND "${CMAKE_COMMAND}"
    "-DTOOL=$<TARGET_FILE:panai-elasticity>" "-DMESH=${CMAKE_CURRENT_SOURCE_DIR}/bar.mesh"
    -DDEVICE=cpu -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
  option(PANAI_TEST_FEM_CUDA "Check the elasticity benchmark with MFEM on CUDA" OFF)
  if(PANAI_TEST_FEM_CUDA)
    add_test(NAME panai-elasticity-cuda COMMAND "${CMAKE_COMMAND}"
      "-DTOOL=$<TARGET_FILE:panai-elasticity>" "-DMESH=${CMAKE_CURRENT_SOURCE_DIR}/bar.mesh"
      -DDEVICE=cuda:0 -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake")
  endif()
endif()
