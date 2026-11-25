set(output "${CMAKE_CURRENT_BINARY_DIR}/ifc-preview-${KERNEL}.glb")
file(REMOVE "${output}")
execute_process(COMMAND "${TOOL}" "${KERNEL}" "${FIXTURE}" "${output}"
  RESULT_VARIABLE status TIMEOUT 30)
if(NOT status EQUAL 0)
  message(FATAL_ERROR "IFC preview failed: ${status}")
endif()
file(SHA256 "${output}" before)
execute_process(COMMAND "${TOOL}" "${KERNEL}" "${FIXTURE}" "${output}"
  RESULT_VARIABLE status TIMEOUT 30)
file(SHA256 "${output}" after)
if(NOT status EQUAL 65 OR NOT before STREQUAL after)
  message(FATAL_ERROR "IFC preview replaced an existing output")
endif()
