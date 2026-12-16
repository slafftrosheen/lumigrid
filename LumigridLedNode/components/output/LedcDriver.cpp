#include "PwmDriver.hpp"
#ifdef LUMIGRID_REV_E
#include <atomic>
#include "driver/ledc.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lg_board_pins.hpp"

namespace lg {
namespace {
constexpr auto speed = LEDC_HIGH_SPEED_MODE;
constexpr auto timer = LEDC_TIMER_0;
constexpr uint32_t frequency = 1000;
std::atomic<bool> enabled{false};
std::atomic<uint32_t> gate_faults{0};
std::atomic<uint32_t> recovered_gate_faults{0};
bool gate_fault() { return gate_faults.load() != recovered_gate_faults.load(); }
static_assert(board::kPwmCount == LedcDriver::kChannels && LedcDriver::kChannels == 5);
}

esp_err_t LedcDriver::force_disable_outputs() {
    const auto err = gpio_set_level(board::kPcaOe, 1);
    if (err == ESP_OK) enabled.store(false);
    else ++gate_faults;
    return err;
}

bool LedcDriver::is_outputs_enabled() { return enabled.load(); }

esp_err_t LedcDriver::fail(esp_err_t err) {
    const auto gate = force_disable_outputs();
    valid_frame_ = zero_confirmed_ = false;
    diag_.healthy = false;
    diag_.recovery_required = true;
    diag_.last_error = gate == ESP_OK ? err : gate;
    diag_.last_fault_kind = gate == ESP_OK ? PcaFaultKind::LedcError : PcaFaultKind::OutputGateFailed;
    ++diag_.transaction_failures;
    ++diag_.consecutive_failures;
    return diag_.last_error;
}

esp_err_t LedcDriver::init() {
    valid_frame_ = zero_confirmed_ = diag_.initialized = false;
    const auto generation = gate_faults.load();
    diag_.init_core = xPortGetCoreID();
    diag_.address = 0;
    diag_.i2c_hz = 0;
    diag_.pwm_hz = frequency;
    auto err = force_disable_outputs();
    if (err != ESP_OK) return fail(err);
    ledc_timer_config_t cfg{};
    cfg.speed_mode = speed;
    cfg.duty_resolution = LEDC_TIMER_12_BIT;
    cfg.timer_num = timer;
    cfg.freq_hz = frequency;
    cfg.clk_cfg = LEDC_USE_APB_CLK;
    err = ledc_timer_config(&cfg);
    if (err != ESP_OK) return fail(err);
    for (size_t i = 0; i < kChannels; ++i) {
        ledc_channel_config_t output{};
        output.gpio_num = board::kPwmPins[i];
        output.speed_mode = speed;
        output.channel = static_cast<ledc_channel_t>(i);
        output.intr_type = LEDC_INTR_DISABLE;
        output.timer_sel = timer;
        output.duty = 0;
        err = ledc_channel_config(&output);
        if (err != ESP_OK) return fail(err);
    }
    recovered_gate_faults.store(generation);
    if (gate_fault()) return fail(ESP_FAIL);
    diag_.initialized = true;
    diag_.recovery_required = false;
    diag_.last_fault_kind = PcaFaultKind::None;
    return clear();
}

esp_err_t LedcDriver::recover() {
    ++diag_.recovery_attempts;
    const auto err = init();
    if (err == ESP_OK) ++diag_.recovery_successes;
    else ++diag_.recovery_failures;
    return err;
}

esp_err_t LedcDriver::set(uint8_t channel, uint16_t duty) {
    if (channel >= kChannels || duty > 4095) return ESP_ERR_INVALID_ARG;
    values_[channel] = duty;
    return ESP_OK;
}

esp_err_t LedcDriver::set_all(uint16_t duty) {
    if (duty > 4095) return ESP_ERR_INVALID_ARG;
    values_.fill(duty);
    return ESP_OK;
}

esp_err_t LedcDriver::clear() {
    auto err = force_disable_outputs();
    if (err != ESP_OK) return fail(err);
    values_.fill(0);
    return commit();
}

esp_err_t LedcDriver::commit() {
    valid_frame_ = zero_confirmed_ = false;
    if (!diag_.initialized || recovery_required()) return fail(ESP_ERR_INVALID_STATE);
    const auto start = esp_timer_get_time();
    ++diag_.transactions;
    bool all_zero = true;
    // The controller lock serializes writers. LEDC keeps the previous duty
    // running in hardware while the parallel pixel transfer is in progress.
    for (size_t i = 0; i < kChannels; ++i) {
        const auto channel = static_cast<ledc_channel_t>(i);
        auto err = ledc_set_duty(speed, channel, values_[i]);
        if (err == ESP_OK) err = ledc_update_duty(speed, channel);
        if (err != ESP_OK) {
            ++diag_.commit_failures;
            return fail(err);
        }
        all_zero &= values_[i] == 0;
    }
    // New duty latches at a timer boundary. On rearm, wait outside the
    // controller's gate critical section before permitting any old duty out.
    if (!is_outputs_enabled()) {
        esp_rom_delay_us(1000000 / frequency + 50);
        for (size_t i = 0; i < kChannels; ++i) {
            if (ledc_get_duty(speed, static_cast<ledc_channel_t>(i)) != values_[i]) {
                ++diag_.commit_failures;
                return fail(ESP_ERR_INVALID_RESPONSE);
            }
        }
    }
    diag_.last_transaction_us = static_cast<uint32_t>(esp_timer_get_time() - start);
    diag_.total_transaction_us += diag_.last_transaction_us;
    if (diag_.last_transaction_us > diag_.max_transaction_us) diag_.max_transaction_us = diag_.last_transaction_us;
    diag_.consecutive_failures = 0;
    diag_.last_error = ESP_OK;
    diag_.healthy = true;
    valid_frame_ = true;
    zero_confirmed_ = all_zero;
    return ESP_OK;
}

esp_err_t LedcDriver::enable_outputs() {
    if (!valid_frame_ || !diag_.initialized || recovery_required()) return ESP_ERR_INVALID_STATE;
    const auto err = gpio_set_level(board::kPcaOe, 0);
    if (err != ESP_OK) {
        const auto result = fail(err);
        diag_.last_fault_kind = PcaFaultKind::OutputGateFailed;
        return result;
    }
    enabled.store(true);
    return ESP_OK;
}

bool LedcDriver::recovery_required() const { return diag_.recovery_required || gate_fault(); }

PcaDiagnostics LedcDriver::diagnostics() const {
    auto result = diag_;
    if (diag_.initialized) {
        for (size_t i = 0; i < kChannels; ++i)
            result.duty_readback[i] = ledc_get_duty(speed, static_cast<ledc_channel_t>(i));
    }
    if (gate_fault()) {
        result.last_fault_kind = PcaFaultKind::OutputGateFailed;
        result.healthy = false;
        result.recovery_required = true;
    }
    result.outputs_enabled = is_outputs_enabled();
    return result;
}
} // namespace lg
#endif
