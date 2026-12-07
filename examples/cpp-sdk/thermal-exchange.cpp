#include <panai/thermal_exchange.h>
#include <cmath>
#include <iostream>

int main() {
    // A constant 80 W building heat deficit, with 50 W available for 10 s.
    const PanAIThermalSegment input{10.,80.,0.,0.,50.};
    double delivered=0.;
    const int status=panai_thermal_exchange_cpu(&input,1,&delivered,1);
    if(status || std::abs(delivered-500.)>1e-9) return 1;
    std::cout << delivered << " J\n";
    return 0;
}
