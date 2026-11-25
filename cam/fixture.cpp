#include "exact.hpp"
#include <BRepPrimAPI_MakeBox.hxx>
int main(int argc, char** argv) {
    if (argc != 2) return 64;
    panai::cad::writeShape(BRepPrimAPI_MakeBox(10., 8., 4.).Shape(), argv[1]);
    return 0;
}
