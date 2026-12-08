#include <panai/ifc/document.hpp>
#include <iostream>
int main(int argc, char** argv) {
  if (argc != 2) return 2;
  auto name=panai::ifc::getText(argv[1], "1X1ISE3QnCawsG4Ggpzec4", "Name");
  if (!name || *name != "Q355 BP500") return 1;
  std::cout << *name << '\n';
}
