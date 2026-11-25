#pragma once
#include <memory>
#include <ostream>
#include <string>
#include <vector>

namespace panai::casting {
struct ThermalLaw {
    double density, heat, solidus, liquidus, latent, ambient, coreAmbient, dt;
};
class CudaRows {
public:
    CudaRows(const std::vector<int>& devices, int n, const int* offsets, const int* columns,
             bool prepareOrderedSweeps = false);
    ~CudaRows();
    CudaRows(const CudaRows&) = delete;
    CudaRows& operator=(const CudaRows&) = delete;
    void coefficients(const double* values);
    void multiply(const double* x, double* result);
    void symmetricSweeps(double* solution, const double* source, int count);
    void prepareThermal(const ThermalLaw& law, const double* mass, const double* wall,
                        const double* core, const double* energy, const double* solidTime);
    void thermalStep(const double* temperature, int step, double* energy, double* solidTime,
                     double* nextTemperature, double& wallAndCoreLoss, double& coreLoss);
    std::string evidence() const;
    static std::vector<int> parseDevices(const std::string& value);
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}
