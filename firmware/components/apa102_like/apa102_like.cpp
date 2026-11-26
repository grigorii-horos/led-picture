#include "apa102_like.h"
#include "esphome/core/helpers.h"
#include <cmath>
#if defined(USE_ESP32) && __has_include("driver/usb_serial_jtag.h")
#include "driver/usb_serial_jtag.h"
#define HD107S_HAS_USB_JTAG 1
#endif

namespace esphome::apa102_like {

static const char *const TAG = "apa102_like";

Apa102LikeStrip::Apa102LikeStrip(uint16_t num_leds) : num_leds_(num_leds) {
  RAMAllocator<uint8_t> allocator;
  this->buffer_size_ = num_leds * 4 + 8;
  this->buf_ = allocator.allocate(this->buffer_size_);
  this->effect_data_ = allocator.allocate(num_leds);
  if (this->buf_ == nullptr || this->effect_data_ == nullptr)
    return;
  memset(this->buf_, 0xFF, this->buffer_size_);  // LED headers and end frame
  memset(this->buf_, 0, 4);                       // start frame
  memset(this->effect_data_, 0, num_leds);
}

void Apa102LikeStrip::setup() {
  if (this->effect_data_ == nullptr || this->buf_ == nullptr) {
    ESP_LOGE(TAG, "Failed to allocate buffers for %u LEDs", this->num_leds_);
    this->mark_failed();
    return;
  }
  this->spi_setup();
  RAMAllocator<uint8_t> allocator;
  this->tx_ = allocator.allocate(this->buffer_size_);
  this->out_ = allocator.allocate(this->buffer_size_);
  if (this->tx_ != nullptr && this->out_ != nullptr &&
      xTaskCreatePinnedToCore(Apa102LikeStrip::send_task, "hd107s_tx", 3072, this, 1, &this->task_, 0) == pdPASS) {
    ESP_LOGD(TAG, "Background sending on core 0");
  } else {
    this->task_ = nullptr;
    ESP_LOGW(TAG, "Background task not started, sending inline");
  }
}

void Apa102LikeStrip::send_task(void *arg) {
  auto *self = static_cast<Apa102LikeStrip *>(arg);
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    for (;;) {
      portENTER_CRITICAL(&self->mux_);
      if (!self->pending_) {
        portEXIT_CRITICAL(&self->mux_);
        break;
      }
      memcpy(self->out_, self->tx_, self->buffer_size_);
      self->pending_ = false;
      portEXIT_CRITICAL(&self->mux_);
      self->enable();
      self->write_array(self->out_, self->buffer_size_);
      self->disable();
    }
  }
}

light::LightTraits Apa102LikeStrip::get_traits() {
  auto traits = light::LightTraits();
  traits.set_supported_color_modes({light::ColorMode::RGB});
  return traits;
}

void Apa102LikeStrip::dump_config() {
  ESP_LOGCONFIG(TAG,
                "HD107S LED Strip:\n"
                "  LEDs: %u\n"
                "  Max brightness: %.0f%%\n"
                "  Brightness gamma: %.2f\n"
                "  Max current: %u mA (%u mA per channel)\n"
                "  Data rate: %u kHz",
                this->num_leds_, this->max_brightness_ * 100.0f, this->brightness_gamma_,
                (unsigned) this->max_current_, (unsigned) this->led_current_,
                (unsigned) (this->data_rate_ / 1000));
}

void Apa102LikeStrip::update_state(light::LightState *state) {
  auto val = state->current_values;
  float b = val.get_brightness() * val.get_state();
  b = std::pow(std::max(b, 0.0f), this->brightness_gamma_);
  // brightness: the 5-bit field (32 levels) + the colours scaled where the scale asks for it
  // the slider -> the brightness scale (owner 2026-11-23, see split() in the header)
  int lvl = 0;
  float fac = 0.f;
  if (b <= 0.f) {
    this->b_ = 0.f;
  } else {
    this->b_ = slider_b(std::max(1, std::min(255, (int) std::lround(b * 255.f))));
    split(this->b_, lvl, fac);
  }
  this->global_ = (uint8_t) lvl;
  // a plain colour gets the colour factor through the colour correction; an effect (the picture)
  // scales its colours itself, together with its own shifts - full here, or it would be twice
  this->correction_.set_local_brightness(
      !this->global_ ? 0 : this->is_effect_active() ? 255 : (uint8_t) std::lround(255 * fac));
  if (this->is_effect_active()) {
    this->schedule_show();
    return;
  }
  this->all() = light::color_from_light_color_values(val);
  this->schedule_show();
}

void Apa102LikeStrip::write_state(light::LightState *state) {
  if (this->is_failed())
    return;
  uint8_t level = this->global_;
  if (level > 0 && millis() - this->override_at_ < 200)
    level = std::max<uint8_t>(1, std::min<uint8_t>(31, this->override_level_));
  uint32_t max_current = this->max_current_;
#ifdef HD107S_HAS_USB_JTAG
  if (this->usb_max_level_ > 0) {
    const bool usb = usb_serial_jtag_is_connected();
    if (usb != this->usb_seen_) {
      ESP_LOGW(TAG, usb ? "USB host connected: level <= %u, current <= %u mA" : "USB host gone: normal limits",
               this->usb_max_level_, (unsigned) this->usb_max_current_);
      this->usb_seen_ = usb;
    }
    if (usb) {
      level = std::min(level, this->usb_max_level_);
      if (this->usb_max_current_ > 0 && (max_current == 0 || this->usb_max_current_ < max_current))
        max_current = this->usb_max_current_;
    }
  }
#endif
  if (max_current > 0 && level > 0) {
    // estimated draw: sum of channel bytes / 255 * led_current * level / 31
    uint32_t sum = 0;
    for (uint16_t i = 0; i < this->num_leds_; i++) {
      const uint8_t *px = this->buf_ + 5 + i * 4;
      sum += px[0] + px[1] + px[2];
    }
    if (sum > 0) {
      const uint64_t fit = (uint64_t) max_current * 31 * 255 / ((uint64_t) sum * this->led_current_);
      if (fit < level) {
        level = (uint8_t) std::max<uint64_t>(1, fit);
        if (level != this->limited_)
          ESP_LOGD(TAG, "Current limit: level %u -> %u", this->global_, level);
      }
    }
  }
  this->limited_ = level;
  this->send_(level);
}

// write the buffer out at this 5-bit level (also updates the consumption estimate)
void Apa102LikeStrip::send_(uint8_t level) {
  {  // consumption estimate of what goes out now (after the limiter)
    uint32_t sum = 0;
    for (uint16_t i = 0; i < this->num_leds_; i++) {
      const uint8_t *px = this->buf_ + 5 + i * 4;
      sum += px[0] + px[1] + px[2];
    }
    const uint32_t now = millis();
    this->mams_ += (double) this->last_ma_ * (uint32_t) (now - this->last_t_);
    this->last_t_ = now;
    this->last_ma_ = (uint32_t) ((uint64_t) sum * this->led_current_ * level / (255 * 31));
  }
  const uint8_t header = 0xE0 | level;
  for (uint16_t i = 0; i < this->num_leds_; i++)
    this->buf_[4 + i * 4] = header;
  if (this->task_ != nullptr) {
    portENTER_CRITICAL(&this->mux_);
    memcpy(this->tx_, this->buf_, this->buffer_size_);
    this->pending_ = true;
    portEXIT_CRITICAL(&this->mux_);
    xTaskNotifyGive(this->task_);
    return;
  }
  this->enable();
  this->write_array(this->buf_, this->buffer_size_);
  this->disable();
}

light::ESPColorView Apa102LikeStrip::get_view_internal(int32_t index) const {
  size_t pos = index * 4 + 5;  // header at pos-1, then B G R
  return {this->buf_ + pos + 2, this->buf_ + pos + 1, this->buf_ + pos + 0, nullptr,
          this->effect_data_ + index, &this->correction_};
}

}  // namespace esphome::apa102_like
