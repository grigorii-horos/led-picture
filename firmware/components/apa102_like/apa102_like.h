#pragma once
#include <algorithm>
#include <cmath>

#include "esphome/core/component.h"
#include "esphome/core/log.h"
#include "esphome/components/light/addressable_light.h"
#include "esphome/components/spi/spi.h"
#include "esphome/core/hal.h"
#include "esphome/components/lp_common/scale.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace esphome::apa102_like {

// Frame: 4 x 0x00 start, then per LED [0xE0 | global(0..31)] B G R, then 4 x 0xFF end.
// Brightness: the slider's 255 positions -> the 5-bit global field (32 levels, at least 1
// while on) + a colour factor where the scale needs one - see lp_common/scale.h.
class Apa102LikeStrip : public light::AddressableLight,
                       public spi::SPIDevice<spi::BIT_ORDER_MSB_FIRST, spi::CLOCK_POLARITY_HIGH,
                                             spi::CLOCK_PHASE_TRAILING, spi::DATA_RATE_1MHZ> {
 public:
  explicit Apa102LikeStrip(uint16_t num_leds);
  void setup() override;
  float get_setup_priority() const override { return setup_priority::IO; }
  int32_t size() const override { return this->num_leds_; }
  light::LightTraits get_traits() override;
  void dump_config() override;
  void update_state(light::LightState *state) override;
  void write_state(light::LightState *state) override;
  void clear_effect_data() override { memset(this->effect_data_, 0, this->num_leds_); }

  void set_max_brightness(float v) { this->max_brightness_ = v; }
  void set_brightness_gamma(float v) { this->brightness_gamma_ = v; }
  void set_max_current(uint32_t ma) { this->max_current_ = ma; }
  void set_led_current(uint32_t ma) { this->led_current_ = ma; }
  void set_usb_guard(uint8_t level, uint32_t ma) { this->usb_max_level_ = level; this->usb_max_current_ = ma; }

  // estimated strip current, mA, averaged since the last call (owner 2026-11-18: consumption
  // in HA). LEDs only: channel bytes / 255 * led_current * level / 31 of every frame sent,
  // weighted by how long it was shown; the board and the chips' idle draw are added in YAML.
  float take_avg_ma() {
    const uint32_t now = millis();
    this->mams_ += (double) this->last_ma_ * (uint32_t) (now - this->last_t_);
    this->last_t_ = now;
    const uint32_t span = now - this->win_t0_;
    const float avg = span ? (float) (this->mams_ / span) : (float) this->last_ma_;
    this->mams_ = 0;
    this->win_t0_ = now;
    return avg;
  }
  // level from the HA brightness (0 = off), for effects that do their own levels
  uint8_t base_level() const { return this->global_; }
  // the brightness scale (lp_common/scale.h; params from the profile via set_scale)
  void set_scale(int virtual_positions, int modifier_only_levels, float mod_ratio, float fill_to_level) {
    this->scale_ = {virtual_positions, modifier_only_levels, mod_ratio, fill_to_level, 32};
  }
  float mod_ratio() const { return this->scale_.mod_ratio; }
  float slider_b(int pos) const { return lp_scale::slider_b(this->scale_, pos); }
  void split(float b, int &level, float &factor) const { lp_scale::split(this->scale_, b, level, factor); }
  float base_b() const { return this->b_; }   // 0 = off
  // effect asks for this hardware level for the next frames; expires after
  // 200 ms so other effects fall back to the HA level
  void set_level_override(uint8_t level) {
    this->override_level_ = level;
    this->override_at_ = millis();
  }

 protected:
  light::ESPColorView get_view_internal(int32_t index) const override;
  void send_(uint8_t level);

  size_t buffer_size_{};
  uint8_t *effect_data_{nullptr};
  uint8_t *buf_{nullptr};
  uint16_t num_leds_;
  float max_brightness_{1.0f};
  float brightness_gamma_{2.8f};
  uint8_t global_{31};
  lp_scale::Params scale_{51, 2, 1.238f, 4.f, 32};
  float b_{0.f};
  uint32_t max_current_{0};  // mA, 0 = no limiter
  uint32_t led_current_{20};  // mA per colour channel at full level
  uint8_t limited_{0xFF};    // last level the limiter forced, for logging
  uint32_t last_ma_{0}, last_t_{0}, win_t0_{0};  // consumption estimate (take_avg_ma)
  double mams_{0};                                // mA x ms in the current window
  uint8_t usb_max_level_{0};     // 0 = no USB guard
  uint32_t usb_max_current_{0};
  bool usb_seen_{false};
  uint8_t override_level_{0};
  uint32_t override_at_{0};
  // background sending: write_state copies the frame, a task pushes it out
  static void send_task(void *arg);
  TaskHandle_t task_{nullptr};
  portMUX_TYPE mux_ = portMUX_INITIALIZER_UNLOCKED;
  uint8_t *tx_{nullptr};   // latest frame, filled under mux_
  uint8_t *out_{nullptr};  // frame being sent
  bool pending_{false};
};

}  // namespace esphome::apa102_like
