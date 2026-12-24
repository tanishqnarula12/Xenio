// Draws the face on a computer: "mood t level needs" on each line in, one frame of N * N bytes in hex on each line out.
#include <cstdio>
#include "face.hpp"

int main() {
  int mood, needs;
  float t, level;
  while (std::scanf("%d %f %f %d", &mood, &t, &level, &needs) == 4) {
    uint8_t dots[xenio::N * xenio::N];
    xenio::face({static_cast<xenio::Mood>(mood), t, level, needs}, dots);
    for (uint8_t d : dots) std::printf("%02x", d);
    std::printf("\n");
  }
}
