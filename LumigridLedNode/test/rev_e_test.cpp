// Exercise production frame staging, parallel RMT, LEDC, inhibit and recovery.
// Only ESP-IDF boundaries and lifecycle task dispatch are substituted.
#include "OutputController.hpp"
#include "OutputCoreExecutor.hpp"
#include "RuntimeMemory.hpp"
#include "BoardOutputSafety.hpp"
#include "FactoryEffects.hpp"
#include "driver/rmt_tx.h"
#include "driver/ledc.h"
#include <cassert>
#include <cstdio>

namespace lg {
OutputCoreExecutor::OutputCoreExecutor() = default;
OutputCoreExecutor::~OutputCoreExecutor() = default;
OutputCoreExecutor& OutputCoreExecutor::instance() { static OutputCoreExecutor executor; return executor; }
esp_err_t OutputCoreExecutor::execute_init(OutputController* c) { return c->init_on_output_core(); }
esp_err_t OutputCoreExecutor::execute_reconfigure(OutputController* c, const DeviceConfig& cfg) { return c->reconfigure_on_output_core(cfg); }
esp_err_t OutputCoreExecutor::execute_pca_recovery(OutputController* c) { return c->recover_pca_on_output_core(); }
RuntimeMemoryCounters& runtime_memory_counters() { static RuntimeMemoryCounters counters; return counters; }
}

int main() {
    using namespace lg;
#ifdef LUMIGRID_MINI_M1
    constexpr unsigned ports = 1;
#else
    constexpr unsigned ports = 5;
#endif
    static_assert(MAX_RMT_LANES == ports && MAX_PWM_CHANNELS == ports);
    const int data[] = {16,4,17,18,19};
    const int pwm[] = {23,26,27,32,33};
    assert(board::force_outputs_safe_early() == ESP_OK);
    assert(board::get_boot_output_diagnostics().aled_low_mask == (1u<<ports)-1);
    assert(board::sample_pca_oe_level() == 1);
    host_rmt::active = true;
    OutputController out;
    assert(out.init() == ESP_OK && out.is_pwm_available());
    assert(out.pwm().zero_confirmed() && !PwmDriver::is_outputs_enabled());
    DeviceConfig cfg{};
    for (unsigned i=0; i<ports; ++i) {
        assert(channel_hardware(i).gpio == data[i]);
        assert(channel_hardware(8+i).gpio == pwm[i] && host_ledc::pins[i] == pwm[i]);
        cfg.channels[i].enabled = cfg.channels[i+8].enabled = true;
        cfg.channels[i].pixel_count = MAX_PIXELS;
        cfg.channels[i].addressable_type = i%2 ? AddressableType::SK6812 : AddressableType::WS2812;
        cfg.channels[i].pixel_order = i%2 ? PixelOrder::GRBW : PixelOrder::GRB;
        cfg.channels[i+8].rated_full_power_mw = 1000;
    }
    cfg.max_power_mw = 0;
    for (unsigned i=0; i<16; ++i) {
        if (i<ports || (i>=8 && i<8+ports)) continue;
        assert(!channel_present(i) && channel_hardware(i).gpio == -1);
        cfg.channels[i].enabled = true;
        assert(out.reconfigure(cfg) == ESP_ERR_INVALID_ARG);
        cfg.channels[i].enabled = false;
    }
    assert(out.reconfigure(cfg) == ESP_OK);
    assert(out.pwm().set(ports, 1) == ESP_ERR_INVALID_ARG);
    assert(out.pwm().set(0, 4096) == ESP_ERR_INVALID_ARG);
    assert(out.pixels().active_lanes() == ports && host_rmt::channels.size() == ports);
    for (unsigned i=0; i<ports; ++i) assert(host_rmt::channel_at(data[i]));
    const auto before = host_rmt::submissions;
    for (unsigned frame = 0; frame < 1000; ++frame) {
        render_effect(FactoryEffect::HardwareCoexistence, out, frame*19, 64);
        assert(out.try_commit() == ESP_OK);
        assert(host_rmt::submissions == before + (frame+1)*ports);
        assert(PwmDriver::is_outputs_enabled() && board::sample_pca_oe_level() == 0);
        for (unsigned i=0; i<ports; ++i) {
            assert(out.pwm_diagnostics().duty_readback[i] == host_ledc::duties[i]);
            assert(host_ledc::duties[i] == ((frame*19*4+i*512)%4096)*64/255);
            assert(host_rmt::channel_at(data[i])->symbols == MAX_PIXELS*(i%2 ? 32u : 24u)+2);
        }
    }
    assert(host_rmt::max_pending == ports);
    assert(out.pwm_diagnostics().healthy && out.rmt_diagnostics().failed_frames == 0);
    host_gpio::fail_pin = 25;
    host_gpio::fail_level = 1;
    host_gpio::failures = 1;
    assert(PwmDriver::force_disable_outputs() != ESP_OK);
    assert(out.pwm_diagnostics().recovery_required && !out.pwm_diagnostics().healthy);
    assert(out.try_commit() != ESP_OK && board::sample_pca_oe_level() == 1);
    assert(out.recover_pca() == ESP_OK && board::sample_pca_oe_level() == 1);
    for (auto d : host_ledc::duties) assert(d == 0);
    host_gpio::fail_level = 0;
    host_gpio::failures = 1;
    assert(out.try_commit() != ESP_OK && board::sample_pca_oe_level() == 1);
    assert(out.pwm_diagnostics().recovery_required && out.recover_pca() == ESP_OK);
    assert(out.try_commit() == ESP_OK);
    host_ledc::fail_channel = ports-1;
    assert(out.try_commit() != ESP_OK && board::sample_pca_oe_level() == 1);
    assert(out.pwm().recovery_required());
    host_ledc::fail_channel = -1;
    assert(out.recover_pca() == ESP_OK && board::sample_pca_oe_level() == 1);
    for (auto d : host_ledc::duties) assert(d == 0);
    assert(out.try_commit() == ESP_OK);
    out.latch_estop();
    assert(board::sample_pca_oe_level() == 1 && out.try_commit() != ESP_OK);
    assert(out.clear_estop() == ESP_OK);
    host_rmt::stall = true;
    assert(out.try_commit() != ESP_OK && board::sample_pca_oe_level() == 1);
    host_rmt::stall = false;
    assert(out.reconfigure(DeviceConfig{}) == ESP_OK);
    std::printf("PASS 1000 mixed frames, %u RMT lanes and PWM channels, invalid IDs, faults and stop\n", ports);
}
