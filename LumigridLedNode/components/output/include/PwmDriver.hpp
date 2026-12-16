#pragma once
#include "Pca9685Driver.hpp"

#ifndef LUMIGRID_REV_E
namespace lg { using PwmDriver = Pca9685Driver; }
#else
namespace lg {

// Same staged-frame interface and diagnostic wire schema as the original driver.
// No I2C bus, PWM expander or shield pins are claimed on Rev E.
class LedcDriver {
public:
    static constexpr size_t kChannels = MAX_PWM_CHANNELS;
    esp_err_t init();
    esp_err_t recover();
    esp_err_t set(uint8_t channel, uint16_t duty);
    esp_err_t set_all(uint16_t duty);
    esp_err_t commit();
    esp_err_t clear();
    esp_err_t enable_outputs();
    static esp_err_t force_disable_outputs();
    static esp_err_t disable_outputs() { return force_disable_outputs(); }
    static bool is_outputs_enabled();
    bool zero_confirmed() const { return zero_confirmed_; }
    bool recovery_required() const;
    PcaFaultKind last_fault_kind() const { return diag_.last_fault_kind; }
    PcaDiagnostics diagnostics() const;
    const auto& values() const { return values_; }
private:
    esp_err_t fail(esp_err_t err);
    PcaDiagnostics diag_{};
    std::array<uint16_t, kChannels> values_{};
    bool zero_confirmed_ = false;
    bool valid_frame_ = false;
};

using PwmDriver = LedcDriver;
} // namespace lg
#endif
