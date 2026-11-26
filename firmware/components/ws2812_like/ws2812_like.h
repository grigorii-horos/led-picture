#pragma once
#include <algorithm>
#include <cmath>

#include "esphome/core/component.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "esphome/components/light/addressable_light.h"
#include "esphome/components/lp_common/scale.h"
#include "driver/rmt_tx.h"
#include "driver/rmt_encoder.h"

namespace esphome::ws2812_like {

// One-wire strip on RMT. No global brightness field: the player's level (1..31) and the colour
// factor both end up in the colours: out = value * level / 31. The same interface as
// apa102_like (base_b, mod_ratio, split, set_level_override, take_avg_ma) for the player.
// NOT TESTED ON HARDWARE.
class Ws2812LikeStrip : public light::AddressableLight {
 public:
  explicit Ws2812LikeStrip(uint16_t num_leds);
  void setup() override;
  float get_setup_priority() const override { return setup_priority::IO; }
  int32_t size() const override { return this->num_leds_; }
  light::LightTraits get_traits() override;
  void dump_config() override;
  void update_state(light::LightState *state) override;
  void write_state(light::LightState *state) override;
  void clear_effect_data() override { memset(this->effect_data_, 0, this->num_leds_); }

  void set_pin(uint8_t pin) { this->pin_ = pin; }
  void set_timing(uint8_t t0h, uint8_t t0l, uint8_t t1h, uint8_t t1l) {
    this->t0h_ = t0h, this->t0l_ = t0l, this->t1h_ = t1h, this->t1l_ = t1l;
  }
  void set_order(uint8_t order) { this->order_ = order; }
  void set_max_brightness(float v) { this->max_brightness_ = v; }
  void set_brightness_gamma(float v) { this->brightness_gamma_ = v; }
  void set_max_current(uint32_t ma) { this->max_current_ = ma; }
  void set_led_current(uint32_t ma) { this->led_current_ = ma; }
  void set_scale(int virtual_positions, int modifier_only_levels, float mod_ratio, float fill_to_level) {
    this->scale_ = {virtual_positions, modifier_only_levels, mod_ratio, fill_to_level, 0};
  }

  float mod_ratio() const { return this->scale_.mod_ratio; }
  float slider_b(int pos) const { return lp_scale::slider_b(this->scale_, pos); }
  void split(float b, int &level, float &factor) const { lp_scale::split(this->scale_, b, level, factor); }
  float base_b() const { return this->b_; }   // 0 = off
  void set_level_override(uint8_t level) {
    this->override_level_ = level;
    this->override_at_ = millis();
  }
  float take_avg_ma();

 protected:
  light::ESPColorView get_view_internal(int32_t index) const override;
  void send_(uint8_t level);

  uint16_t num_leds_;
  uint8_t *buf_{nullptr};          // R G B per LED (logical order)
  uint8_t *tx_{nullptr};           // wire order, scaled, being sent
  uint8_t *effect_data_{nullptr};
  uint8_t pin_{0}, order_{2};
  uint8_t t0h_{4}, t0l_{8}, t1h_{8}, t1l_{4};
  float max_brightness_{1.f}, brightness_gamma_{1.f};
  uint32_t max_current_{0}, led_current_{12};
  lp_scale::Params scale_{0, 0, 1.238f, 4.f, 0};
  float b_{0.f};
  uint8_t level_{0};
  uint8_t override_level_{0};
  uint32_t override_at_{0};
  uint32_t last_ma_{0}, last_t_{0}, win_t0_{0};
  double mams_{0};
  rmt_channel_handle_t chan_{nullptr};
  rmt_encoder_handle_t enc_{nullptr};
};

}  // namespace esphome::ws2812_like
