#include <panai/thermal_exchange.h>
#include <cmath>
#include <iostream>

int main() {
    const PanAIThermalSegment input{10.,80.,0.,0.,50.};
    double heat=0.;
    if (panai_thermal_exchange_cpu(&input,1,&heat,1) || std::abs(heat-500.)>1e-9)
        return 1;
#ifdef PANAI_TEST_THERMAL_CUDA
    double gpu_heat=0.;
    if (panai_thermal_exchange_cuda(&input,1,&gpu_heat,1) || std::abs(gpu_heat-heat)>1e-9)
        return 5;
#endif
    const PanAIThermalNode rooms[]={{10000.,300.,295.,0.,0.},{10000.,310.,295.,0.,0.}};
    const PanAIThermalEdge partition{0,1,100.};
    double temperatures[2]={}, residual=0.;
    if(panai_thermal_network_step(rooms,2,&partition,1,60.,temperatures,&residual))
        return 2;
    if(std::abs(temperatures[0]+temperatures[1]-610.)>1e-9 ||
       temperatures[0]<=300. || temperatures[1]>=310.)
        return 3;
    const double left=temperatures[0],right=temperatures[1];
    if(!panai_thermal_network_step(rooms,2,&partition,1,0.,temperatures,&residual) ||
       temperatures[0]!=left || temperatures[1]!=right)
        return 4;
    std::cout << "Civil thermal C ABI: " << heat << " J, two-room conservation and rejection passed\n";
}
