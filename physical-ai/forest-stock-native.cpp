#include <algorithm>
#include <cmath>
#include <exception>
#include <iomanip>
#include <iostream>
#include <locale>
#include <sstream>
#include <string>

#include "VolumeLibrary.h"
#include "WeightFactorAndRefData.h"
#include "WeightFactorAndRefDataResolver.h"

static_assert(refSpeciesData[sp999Index][0] == 999, "FSvolLib FIA 999 fallback index must match its lookup table");

int main()
{
    std::cin.imbue(std::locale::classic());
    std::cout.imbue(std::locale::classic());
    std::cout << std::setprecision(17);
    std::size_t row = 0;
    std::string line;
    while (std::getline(std::cin, line))
    {
        ++row;
        try
        {
            VolumeCalculationOptions options{};
            TreeMeasurment tree{};
            std::istringstream fields(line);
            std::string extra;
            if (!(fields >> options.fiaCode >> options.region >> options.forest >> options.district
                         >> options.ecoRegion >> tree.dbh >> tree.totalHeight) || fields >> extra ||
                options.fiaCode < 1 || options.fiaCode > 999 || options.region < 1 || options.region > 10 ||
                options.forest < 1 || options.forest > 99 || options.district < 1 || options.district > 99 ||
                options.ecoRegion.size() != 4 || options.ecoRegion == "0000" ||
                !std::isfinite(tree.dbh) || tree.dbh < 1 || tree.dbh > 150 ||
                !std::isfinite(tree.totalHeight) || tree.totalHeight <= 4.5 || tree.totalHeight > 400)
            {
                std::cerr << "Invalid FIA measurement at row " << row << '\n';
                return 2;
            }
            const auto row_end = refSpeciesData.begin() + sp999Index;
            const auto known = std::lower_bound(refSpeciesData.begin(), row_end, options.fiaCode,
                [](const auto& fields, int code) { return fields[0] < code; });
            if (known == row_end || (*known)[0] != options.fiaCode)
            {
                std::cerr << "Unsupported NSVB species at row " << row << '\n';
                return 2;
            }
            const auto species = getRefSpeciesData(options.fiaCode);
            if (species.errorCode || species.jenkinsSpeciesGroupCD < 1 ||
                species.jenkinsSpeciesGroupCD > 9)
            {
                std::cerr << "Unsupported NSVB species at row " << row << '\n';
                return 2;
            }
            options.volumeCalculationOptions = VolumeCalculationType::FIA;
            options.primaryProduct = 1;
            options.secondaryProduct = 2;
            auto& volume = VolumeLibrary::getInstance();
            std::ostringstream expected;
            expected << "NVB" << options.ecoRegion << std::setw(3) << std::setfill('0') << options.fiaCode;
            options.volumeEquationNumberOverride = volume.GetVolumeEquationNumber(options);
            if (options.volumeEquationNumberOverride != expected.str())
            {
                std::cerr << "NSVB equation does not match the requested ecoregion at row " << row << '\n';
                return 2;
            }
            const auto result = volume.CalculateVolume(options, tree);
            const auto biomass = result.dryBio.aboveGroundTotal;
            const auto merchantable = result.grossCubicFootPrimary + result.grossCubicFootSecondary;
            if (result.errflag || !std::isfinite(result.totalCubicFoot) || result.totalCubicFoot <= 0 ||
                !std::isfinite(merchantable) || merchantable < 0 || merchantable > result.totalCubicFoot ||
                !std::isfinite(biomass) || biomass <= 0 || !std::isfinite(result.dryBio.foliage) ||
                result.dryBio.foliage < 0 || !std::isfinite(result.carbonContent) ||
                result.carbonContent <= 0 || result.carbonContent > biomass)
            {
                std::cerr << "Invalid NSVB estimates at row " << row << " (status " << result.errflag << ")\n";
                return 2;
            }
            std::cout << options.volumeEquationNumberOverride << ',' << result.totalCubicFoot << ','
                      << biomass << ',' << result.dryBio.foliage << ',' << result.carbonContent << ','
                      << merchantable << '\n';
        }
        catch (const std::exception&)
        {
            std::cerr << "NSVB calculation failed at row " << row << '\n';
            return 2;
        }
    }
    return row && std::cin.eof() ? 0 : 2;
}
