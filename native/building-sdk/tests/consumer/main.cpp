#include <panai/ifc/document.hpp>
#include <panai/thermal_exchange.h>
#include <cmath>
#include <iostream>

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    const auto element = panai::ifc::getText(argv[1], "1X1ISE3QnCawsG4Ggpzec4", "Name");
    if (!element || *element != "Q355 BP500") return 3;
    const PanAIThermalSegment sample{10., 80., 0., 0., 50.};
    double heat = 0.;
    if (panai_thermal_exchange_cpu(&sample, 1, &heat, 1) || std::abs(heat - 500.) > 1e-9)
        return 4;
    std::cout << "Building document: " << *element
              << "; independent heat example: " << heat << " J\n";
}
