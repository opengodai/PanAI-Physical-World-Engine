#pragma once
#include "model.hpp"

namespace cae {
// Reference-surface projection for small sliding. Signed weights implement the
// displacement trace and its transpose, so both bodies receive opposite forces.
struct ContactPoint {
    std::map<int,double> trace;
    Vec normal, lastRelative{}, lastShear{};
    double gap0, area, kn, kt, friction;
};
struct ContactState {
    Vec relative{}, shear{};
    double gap{}, pressure{};
};
std::vector<ContactPoint> contactSurface(const Domain&,const std::vector<Contact>&);
ContactState contactForce(const ContactPoint&,const Field&,Field&,Matrix*);
}
