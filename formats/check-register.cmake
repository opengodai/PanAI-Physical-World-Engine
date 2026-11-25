execute_process(
  COMMAND "${TOOL}" "${FIXTURES}/sample.pcd" "${FIXTURES}/translated.pcd" 0.5
  RESULT_VARIABLE status OUTPUT_VARIABLE result ERROR_VARIABLE error
)
if(NOT status EQUAL 0)
  message(FATAL_ERROR "Open3D registration failed: ${status} ${error}")
endif()
string(JSON backend GET "${result}" backend)
string(JSON fitness GET "${result}" fitness)
string(JSON rmse GET "${result}" inlierRmse)
string(JSON translation GET "${result}" sourceToTarget 0 3)
if(NOT backend STREQUAL "cpu" OR fitness LESS 0.999 OR rmse GREATER 0.000001
   OR translation LESS 0.249999 OR translation GREATER 0.250001)
  message(FATAL_ERROR "Unexpected registration result: ${result}")
endif()
