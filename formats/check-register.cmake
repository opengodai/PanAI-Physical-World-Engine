string(REPLACE ":" "-" tag "${DEVICE}")
set(cloud "${CMAKE_CURRENT_BINARY_DIR}/fused-${tag}.npz")
file(REMOVE "${cloud}")
execute_process(
  COMMAND "${TOOL}" "${FIXTURES}/sample.pcd" "${FIXTURES}/translated.pcd" 0.5
    --device "${DEVICE}" --fuse 0.2 "${cloud}"
  RESULT_VARIABLE status OUTPUT_VARIABLE result ERROR_VARIABLE error
)
if(NOT status EQUAL 0)
  message(FATAL_ERROR "Open3D registration failed: ${status} ${error}")
endif()
string(JSON backend GET "${result}" backend)
string(JSON fitness GET "${result}" fitness)
string(JSON rmse GET "${result}" inlierRmse)
string(JSON translation GET "${result}" sourceToTarget 0 3)
string(JSON fused GET "${result}" fusedPoints)
if(DEVICE STREQUAL "cuda:0")
  string(JSON ordinal GET "${result}" cudaDevice)
  if(NOT backend STREQUAL "cuda" OR NOT ordinal EQUAL 0)
    message(FATAL_ERROR "Wrong CUDA device: ${result}")
  endif()
elseif(NOT backend STREQUAL "cpu")
  message(FATAL_ERROR "Wrong CPU backend: ${result}")
endif()
if(NOT EXISTS "${cloud}" OR fused LESS 3 OR fused GREATER 6 OR fitness LESS 0.999 OR rmse GREATER 0.000001
   OR translation LESS 0.249999 OR translation GREATER 0.250001)
  message(FATAL_ERROR "Unexpected registration result: ${result}")
endif()
