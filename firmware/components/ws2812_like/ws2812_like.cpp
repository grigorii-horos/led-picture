#include "ws2812_like.h"
#include "esphome/core/helpers.h"
#include "esp_heap_caps.h"

namespace esphome::ws2812_like {

static const char *const TAG = "ws2812_like";
// wire order of R, G, B for each rgb_order (RGB, RBG, GRB, GBR, BRG, BGR)
static const uint8_t ORDER[6][3] = {{0, 1, 2}, {0, 2, 1}, {1, 0, 2}, {1, 2, 0}, {2, 0, 1}, {2, 1, 0}};

Ws2812LikeStrip::Ws2812LikeStrip(uint16_t num_leds) : num_leds_(num_leds) {
  RAMAllocator<uint8_t> allocator;
  this->buf_ = allocator.allocate(num_leds * 3);
  // the frame on the wire goes out by DMA: internal, DMA-capable memory
  this->tx_ = (uint8_t *) heap_caps_malloc(num_leds * 3, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
  this->effect_data_ = allocator.allocate(num_leds);
  if (this->buf_ != nullptr)
    memset(this->buf_, 0, num_leds * 3);
  if (this->effect_data_ != nullptr)
    memset(this->effect_data_, 0, num_leds);
}

void Ws2812LikeStrip::setup() {
  if (this->buf_ == nullptr || this->tx_ == nullptr || this->effect_data_ == nullptr) {
    ESP_LOGE(TAG, "Failed to allocate buffers for %u LEDs", this->num_leds_);
    this->mark_failed();
    return;
  }
  rmt_tx_channel_config_t cfg = {};
  cfg.gpio_num = (gpio_num_t) this->pin_;
  cfg.clk_src = RMT_CLK_SRC_DEFAULT;
  cfg.resolution_hz = 10000000;   // 0.1 us ticks
  // DMA (ESP32-S3): the whole frame streams without refill interrupts, so flash writes
  // (uploads) and Wi-Fi load cannot stall it mid-frame and latch half a picture
  cfg.mem_block_symbols = 1024;
  cfg.trans_queue_depth = 1;
  cfg.flags.with_dma = 1;
  rmt_bytes_encoder_config_t ec = {};
  ec.bit0 = {.duration0 = this->t0h_, .level0 = 1, .duration1 = this->t0l_, .level1 = 0};
  ec.bit1 = {.duration0 = this->t1h_, .level0 = 1, .duration1 = this->t1l_, .level1 = 0};
  ec.flags.msb_first = 1;
  if (rmt_new_tx_channel(&cfg, &this->chan_) != ESP_OK || rmt_new_bytes_encoder(&ec, &this->enc_) != ESP_OK ||
      rmt_enable(this->chan_) != ESP_OK) {
    ESP_LOGE(TAG, "RMT setup failed on GPIO%u", this->pin_);
    this->mark_failed();
  }
}

light::LightTraits Ws2812LikeStrip::get_traits() {
  auto traits = light::LightTraits();
  traits.set_supported_color_modes({light::ColorMode::RGB});
  return traits;
}

void Ws2812LikeStrip::dump_config() {
  ESP_LOGCONFIG(TAG,
                "One-wire LED strip (not tested on hardware):\n"
                "  LEDs: %u, GPIO%u\n"
                "  Max current: %u mA (%u mA per channel)",
                this->num_leds_, this->pin_, (unsigned) this->max_current_, (unsigned) this->led_current_);
}

void Ws2812LikeStrip::update_state(light::LightState *state) {
  auto val = state->current_values;
  float b = std::pow(std::max(val.get_brightness() * val.get_state(), 0.0f), this->brightness_gamma_);
  int lvl = 0;
  float fac = 0.f;
  if (b <= 0.f) {
    this->b_ = 0.f;
  } else {
    this->b_ = this->slider_b(std::max(1, std::min(255, (int) std::lround(b * 255.f))));
    this->split(this->b_, lvl, fac);
  }
  this->level_ = (uint8_t) lvl;
  // a plain colour gets the colour factor through the correction; an effect scales itself
  this->correction_.set_local_brightness(
      !this->level_ ? 0 : this->is_effect_active() ? 255 : (uint8_t) std::lround(255 * fac));
  if (!this->is_effect_active())
    this->all() = light::color_from_light_color_values(val);
  this->schedule_show();
}

void Ws2812LikeStrip::write_state(light::LightState *state) {
  if (this->is_failed())
    return;
  uint8_t level = this->level_;
  if (level > 0 && millis() - this->override_at_ < 200)
    level = std::max<uint8_t>(1, std::min<uint8_t>(31, this->override_level_));
  if (this->max_current_ > 0 && level > 0) {   // same estimate as apa102_like
    uint32_t sum = 0;
    for (uint16_t i = 0; i < this->num_leds_ * 3; i++)
      sum += this->buf_[i];
    if (sum > 0) {
      const uint64_t fit = (uint64_t) this->max_current_ * 31 * 255 / ((uint64_t) sum * this->led_current_);
      if (fit < level)
        level = (uint8_t) std::max<uint64_t>(1, fit);
    }
  }
  this->send_(level);
}

void Ws2812LikeStrip::send_(uint8_t level) {
  // the previous frame must be out before tx_ changes (40 ms apart: normally long done);
  // still busy - skip this frame rather than change the buffer under the DMA
  if (rmt_tx_wait_all_done(this->chan_, 50) != ESP_OK)
    return;
  uint32_t sum = 0;
  const uint8_t *o = ORDER[this->order_];
  for (uint16_t i = 0; i < this->num_leds_; i++)
    for (int c = 0; c < 3; c++) {
      const uint8_t v = (uint8_t) ((this->buf_[i * 3 + o[c]] * (uint32_t) level + 15) / 31);
      this->tx_[i * 3 + c] = v;
      sum += v;
    }
  const uint32_t now = millis();
  this->mams_ += (double) this->last_ma_ * (uint32_t) (now - this->last_t_);
  this->last_t_ = now;
  this->last_ma_ = (uint32_t) ((uint64_t) sum * this->led_current_ / 255);
  rmt_transmit_config_t tc = {};
  tc.loop_count = 0;
  if (rmt_transmit(this->chan_, this->enc_, this->tx_, this->num_leds_ * 3, &tc) != ESP_OK)
    ESP_LOGW(TAG, "RMT transmit failed");
}

float Ws2812LikeStrip::take_avg_ma() {
  const uint32_t now = millis();
  this->mams_ += (double) this->last_ma_ * (uint32_t) (now - this->last_t_);
  this->last_t_ = now;
  const uint32_t span = now - this->win_t0_;
  const float avg = span ? (float) (this->mams_ / span) : (float) this->last_ma_;
  this->mams_ = 0;
  this->win_t0_ = now;
  return avg;
}

light::ESPColorView Ws2812LikeStrip::get_view_internal(int32_t index) const {
  uint8_t *p = this->buf_ + index * 3;
  return {p + 0, p + 1, p + 2, nullptr, this->effect_data_ + index, &this->correction_};
}

}  // namespace esphome::ws2812_like
