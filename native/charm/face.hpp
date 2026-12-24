// XENIO's face on the charm: a round screen of dots, cream on black with a little red. Plain C++ without anything of the board in it, so it is tried on a computer
// (tests/test_charm.py). The firmware asks for a frame about 30 times a second and paints one small circle for each dot.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace xenio {

constexpr int N = 31;           // dots across
constexpr uint8_t RED = 0x80;   // the top bit: this dot is red. The other seven: how bright it is

enum class Mood : uint8_t { Rest, Listening, Thinking, Speaking, Ringing, Happy, Music, Asleep };

struct Look {
  Mood mood = Mood::Rest;
  float t = 0;      // seconds since it was switched on
  float level = 0;  // how loud you, XENIO or the song are right now, 0 to 1
  int needs = 0;    // how many things wait for you
};

namespace detail {
inline float soft(float inside) { return std::clamp(inside + 0.5f, 0.f, 1.f); }  // an edge that is one dot wide
inline float wave(float t, float every) { return 0.5f + 0.5f * std::sin(t * 6.2831853f / every); }

/// 0: open, 1: shut. A blink every four seconds or so, never at an even pace, and now and then two.
inline float blink(float t) {
  const float in = std::fmod(t, 9.7f);
  for (float at : {2.1f, 6.3f, 6.65f}) {
    const float d = std::fabs(in - at);
    if (d < 0.11f) return 1 - d / 0.11f;
  }
  return 0;
}

/// Where it looks: still for a while, then somewhere else.
inline float glance(float t, float every, float far) {
  const float n = std::floor(t / every), in = std::clamp((t / every - n) * every / 0.25f, 0.f, 1.f);
  auto spot = [far](float k) { return far * std::round(std::sin(k * 12.9898f + 1.3f) * 1.4f) / 1.4f; };
  const float s = in * in * (3 - 2 * in);
  return spot(n - 1) * (1 - s) + spot(n) * s;
}

/// A round-cornered eye, wide and high in dots.
inline float eye(float x, float y, float w, float h) {
  const float r = std::min({w, h, 2.2f}), dx = std::max(std::fabs(x) - (w - r), 0.f), dy = std::max(std::fabs(y) - (h - r), 0.f);
  return soft(r - std::sqrt(dx * dx + dy * dy));
}
}  // namespace detail

/// One frame. out[row * N + column].
inline void face(const Look& look, uint8_t out[N * N]) {
  using namespace detail;
  const float t = look.t, level = std::clamp(look.level, 0.f, 1.f), mid = (N - 1) / 2.f, edge = mid + 0.35f;
  const Mood m = look.mood;
  float w = 2.6f, h = 4.2f * (1 - 0.88f * blink(t)), gx = glance(t, 3.1f, 2.f), gy = glance(t + 40, 4.3f, 1.f), shake = 0, dim = 1;
  if (m == Mood::Listening) { h = 5.f - 0.6f * level; w = 2.9f; gx = gy = 0; }
  if (m == Mood::Thinking) { gx = 2.4f * std::sin(t * 1.7f); gy = -2.4f; h = 3.4f; }
  if (m == Mood::Speaking) { gx *= 0.4f; gy = 0; h = std::max(0.6f, h * (0.86f + 0.2f * level)); }
  if (m == Mood::Ringing) { h = 4.8f; gx = gy = 0; shake = std::fmod(t, 1.6f) < 0.8f ? 0.9f * std::sin(t * 38) : 0; }
  if (m == Mood::Music) { gx = 1.6f * std::sin(t * 3.4f); gy = 1.4f * level; }
  if (m == Mood::Asleep) { gx = 0; gy = 1.5f + 0.5f * std::sin(t * 0.9f); dim = 0.3f + 0.12f * wave(t, 7); }
  for (int row = 0; row < N; row++) {
    for (int col = 0; col < N; col++) {
      const float x = col - mid, y = row - mid, r = std::sqrt(x * x + y * y);
      uint8_t& dot = out[row * N + col];
      dot = 0;
      if (r > edge) continue;
      const float ex = std::fabs(x - gx - shake) - 5.f, ey = y - gy + 0.6f;
      float eyes;
      if (m == Mood::Happy || m == Mood::Music) {  // two arches
        const float a = std::sqrt(ex * ex + (ey - 1.6f) * (ey - 1.6f));
        eyes = ey > 1.6f ? 0 : soft(0.75f - std::fabs(a - 2.9f));
      } else if (m == Mood::Asleep) {  // two lashes
        eyes = std::fabs(ex) <= 3.f ? soft(0.45f - std::fabs(ey - 0.12f * (9 - ex * ex) + 1)) : 0;
      } else {
        eyes = eye(ex, ey, w, h);
      }
      float glow = 0.05f * soft(edge - r), red = 0;  // the dots that are off are just there, as on the back of a printed page
      const float round = std::atan2(y, x), rim = soft(1.f - std::fabs(r - (mid - 0.6f)));
      if (m == Mood::Listening) glow = std::max(glow, rim * (0.25f + 0.75f * level) * (0.6f + 0.4f * std::sin(round * 6 + t * 5)));
      if (m == Mood::Thinking) { const float behind = std::fmod(round - t * 3.2f + 62.831853f * 8, 6.2831853f); glow = std::max(glow, rim * std::pow(behind / 6.2831853f, 4.f)); }
      if (m == Mood::Speaking) {  // a mouth that moves with the words
        const float half = 1.2f + 3.2f * level, high = 0.35f + 1.7f * level;
        eyes = std::max(eyes, eye(x, y - 8.f, half, high));
        glow = std::max(glow, rim * 0.5f * level);
      }
      if (m == Mood::Ringing) { const float out_ = std::fmod(t * 9, mid + 6); red = std::max(rim * wave(t, 0.8f), soft(0.9f - std::fabs(r - out_)) * 0.45f * (r / mid)); }
      if (m == Mood::Music) {  // bars that stand at the rim
        const float bar = std::floor((round + 3.14159265f) / 6.2831853f * 28), tall = 1.f + 4.f * level * std::fabs(std::sin(bar * 2.4f + t * 6));
        if (std::fmod(bar, 2.f) == 0) glow = std::max(glow, 0.8f * soft(r - (mid - tall)));
      }
      if (look.needs > 0 && m != Mood::Ringing && m != Mood::Speaking && row == N - 5) {  // one red dot for each thing that waits, five at most
        const int n = std::min(look.needs, 5), at = col - (N / 2 - (n - 1));
        if (at >= 0 && at % 2 == 0 && at / 2 < n) red = m == Mood::Asleep ? 0.5f : 1;
      }
      const float light = std::clamp(std::max(eyes, glow) * dim, 0.f, 1.f);
      dot = red > light ? uint8_t(RED | uint8_t(std::min(red, 1.f) * 127)) : uint8_t(light * 127);
    }
  }
}

}  // namespace xenio
