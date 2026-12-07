#include <panai/thermal_exchange.h>
#include <cmath>
#include <iostream>

int main() {
    // A constant 80 W building heat deficit, with 50 W available for 10 s.
    const PanAIThermalSegment input{10.,80.,0.,0.,50.};
    double delivered=0.;
    const int status=panai_thermal_exchange_cpu(&input,1,&delivered,1);
    if(status || std::abs(delivered-500.)>1e-9) return 1;
    const PanAIThermalNode nodes[]={{10000.,300.,295.,0.,0.},{10000.,310.,295.,0.,0.}};
    const PanAIThermalEdge edge{0,1,100.};
    double temperatures[2]={}, residual=0.;
    if(panai_thermal_network_step(nodes,2,&edge,1,60.,temperatures,&residual)) return 2;
    if(std::abs(temperatures[0]+temperatures[1]-610.)>1e-9) return 3;
    std::cout << delivered << " J; conservative network residual " << residual << " W\n";
    return 0;
}
