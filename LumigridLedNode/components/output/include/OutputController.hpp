#pragma once
#include <atomic>
#include <functional>
#include "AddressableDriver.hpp"
#include "PwmDriver.hpp"
#include "SignageTypes.hpp"
#include "PowerModel.hpp"

#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

namespace lg {

enum class OutputFaultDomain : uint8_t {
    None = 0,
    AddressableRmt,
    PcaI2c,
    Topology,
    Safety,
};

inline const char* output_fault_domain_name(OutputFaultDomain d) {
    switch (d) {
        case OutputFaultDomain::None: return "none";
        case OutputFaultDomain::AddressableRmt: return "addressable_rmt";
        case OutputFaultDomain::PcaI2c: return board::kPwmCount == 5 ? "ledc" : "pca_i2c";
        case OutputFaultDomain::Topology: return "topology";
        case OutputFaultDomain::Safety: return "safety";
        default: return "unknown";
    }
}

class OutputController;

/// Controlled output transaction RAII object (Batch 8 Item 8).
/// Enforces single-lock acquisition, staging method scoping, safety gate pass on commit,
/// and automatic deterministic unlock upon destructor exit.
class OutputTransaction {
public:
    explicit OutputTransaction(OutputController& controller);
    ~OutputTransaction();

    OutputTransaction(const OutputTransaction&) = delete;
    OutputTransaction& operator=(const OutputTransaction&) = delete;

    OutputTransaction(OutputTransaction&& other) noexcept;
    OutputTransaction& operator=(OutputTransaction&& other) noexcept;

    AddressableDriver& pixels();
    PwmDriver& pwm();

    esp_err_t commit(const OutputPowerRequest* power_request = nullptr);
    esp_err_t abort();
    bool is_active() const { return active_; }

private:
    OutputController* controller_;
    bool active_ = false;
};

struct BlackoutResult {
    esp_err_t addressable_result = ESP_OK;
    esp_err_t pwm_result = ESP_OK;
    bool addressable_confirmed = false;
    bool pwm_confirmed = false;

    BlackoutResult() = default;
    BlackoutResult(const AddressableCommitResult& a)
        : addressable_result(a.result),
          pwm_result(ESP_OK),
          addressable_confirmed(a.result == ESP_OK),
          pwm_confirmed(false) {}

    operator esp_err_t() const {
        return (addressable_result != ESP_OK) ? addressable_result : pwm_result;
    }
};

struct OutputCommitMetrics {
    uint64_t attempted = 0;
    uint64_t successful = 0;
    uint64_t failed = 0;

    uint32_t last_total_us = 0;
    uint32_t max_total_us = 0;

    uint32_t last_addressable_us = 0;
    uint32_t max_addressable_us = 0;

    uint32_t last_pwm_us = 0;
    uint32_t max_pwm_us = 0;

    uint32_t last_error = 0;
    uint8_t  last_failed_lane = kNoFailedLane;
};

struct OutputMemoryAdmission {
    bool accepted = false;

    uint32_t generic_required = 0;
    uint32_t internal_required = 0;

    uint32_t free_8bit = 0;
    uint32_t free_internal = 0;

    uint32_t largest_8bit = 0;
    uint32_t largest_internal = 0;

    uint32_t generic_reserve = 0;
    uint32_t internal_reserve = 0;

    const char* rejection_reason = nullptr;
};

OutputMemoryAdmission check_output_memory_admission(
    const DeviceConfig& candidate,
    uint32_t generic_reserve = 16u * 1024u,
    uint32_t internal_reserve = kPostTopologyInternalReserveBytes);

struct OutputTopologySnapshot {
    struct Addressable {
        bool enabled = false;
        uint16_t pixels = 0;
        AddressableType type = AddressableType::WS2812;
        PixelOrder order = PixelOrder::GRB;
    } addressable[8];

    bool pwm_enabled[8] = {};

    bool valid = false;
    uint32_t generation = 0;
};

/// Controls all output hardware (addressable LEDs + PWM).
///
/// Thread-safety: All physical output commits MUST pass the try_commit() safety gate.
/// Mutex synchronization protects driver access. Controlled transaction API ensures RAII locking.
class OutputController {
public:
    using CommitObserver = std::function<void(esp_err_t commit_result)>;

    OutputController();
    ~OutputController();

    esp_err_t init();
    esp_err_t init_on_output_core();
    
    // Reconfigures hardware driver layers based on logical configuration
    esp_err_t reconfigure(const DeviceConfig& cfg);
    esp_err_t reconfigure_on_output_core(const DeviceConfig& cfg);
    esp_err_t rollback_to_last_good_topology();
    esp_err_t recover_pca();
    esp_err_t recover_pca_on_output_core();
    
    OutputFaultDomain last_fault_domain() const { return last_fault_domain_.load(std::memory_order_acquire); }
    void clear_fault_domain() { last_fault_domain_.store(OutputFaultDomain::None, std::memory_order_release); }
    
    RmtDiagnostics rmt_diagnostics() const { return read_locked([this] { return pixels_.diagnostics(); }); }
    PcaDiagnostics pwm_diagnostics() const { return read_locked([this] { return pwm_.diagnostics(); }); }

    BlackoutResult blackout();

    /// Unified physical output safety gate
    esp_err_t try_commit();

    /// Commit while caller already holds lock()
    esp_err_t try_commit_locked(const OutputPowerRequest* power_request = nullptr);

    /// Validate a rendered configuration against current hardware while the
    /// caller owns an OutputTransaction. A topology swap cannot race staging.
    /// A healthy topology mismatch is retryable; invalid hardware is not.
    esp_err_t validate_frame_topology_locked(const DeviceConfig& cfg) const;

    /// Begin a controlled RAII transaction (Batch 8 Item 8)
    OutputTransaction begin_transaction() {
        return OutputTransaction(*this);
    }

    void set_commit_observer(CommitObserver observer) {
        // Commits invoke the observer while holding this lock. Replacing it
        // must wait for an entered callback before releasing its captures.
        // Before successful controller initialization there is no active commit.
        if (!mutex_) {
            commit_observer_ = std::move(observer);
            return;
        }
        lock();
        commit_observer_ = std::move(observer);
        unlock();
    }

    void set_output_enabled(bool enabled);
    bool output_enabled() const { return output_enabled_.load(std::memory_order_acquire); }

    bool is_topology_valid() const { return topology_valid_.load(std::memory_order_acquire); }
    uint32_t topology_generation() const { return topology_generation_.load(std::memory_order_acquire); }
    const OutputTopologySnapshot& last_known_good_snapshot() const { return last_known_good_snapshot_; }

    uint32_t topology_reconfigure_attempts() const { return topology_reconfigure_attempts_.load(std::memory_order_relaxed); }
    uint32_t topology_reconfigure_failures() const { return topology_reconfigure_failures_.load(std::memory_order_relaxed); }
    uint32_t topology_rollbacks() const { return topology_rollbacks_.load(std::memory_order_relaxed); }
    uint32_t topology_rollback_failures() const { return topology_rollback_failures_.load(std::memory_order_relaxed); }

    uint32_t output_lock_max_wait_us() const { return output_lock_max_wait_us_.load(std::memory_order_relaxed); }
    uint32_t output_lock_contentions() const { return output_lock_contentions_.load(std::memory_order_relaxed); }
    uint32_t lifecycle_max_us() const { return lifecycle_max_us_.load(std::memory_order_relaxed); }
    uint32_t reconfigure_max_us() const { return reconfigure_max_us_.load(std::memory_order_relaxed); }

    bool is_pwm_available() const { return pwm_available_.load(std::memory_order_acquire); }
    void set_pwm_available(bool available) { pwm_available_.store(available, std::memory_order_release); }

    void latch_estop();
    esp_err_t clear_estop();
    // A deferred reset may acknowledge only the stop observed by its caller.
    esp_err_t clear_estop(uint32_t expected_generation);
    uint32_t estop_generation() const { return estop_generation_.load(std::memory_order_acquire); }
    bool is_estop_latched() const { return estop_latched_.load(std::memory_order_acquire); }
    uint32_t failed_commit_count() const { return failed_commit_count_.load(std::memory_order_relaxed); }
    esp_err_t last_commit_error() const { return last_commit_error_.load(std::memory_order_acquire); }
    uint32_t last_commit_time_ms() const { return last_commit_time_ms_.load(std::memory_order_acquire); }
    BlackoutResult last_blackout_result() const { return last_blackout_result_; }

    OutputCommitMetrics commit_metrics() const { return read_locked([this] { return commit_metrics_; }); }
    OutputPowerDiagnostics power_diagnostics() const;

    AddressableDriver& pixels() { return pixels_; }
    const AddressableDriver& pixels() const { return pixels_; }

    PwmDriver& pwm() { return pwm_; }
    const PwmDriver& pwm() const { return pwm_; }

    /// Acquire the output mutex with contention tracking.
    void lock();
    void unlock();

    void set_power_config(const DeviceConfig& cfg) {
        lock();
        power_cfg_ = cfg;
        unlock();
    }
    const DeviceConfig& power_config() const { return power_cfg_; }

    friend class OutputTransaction;

private:
    OutputPowerDiagnostics enforce_power_guard_locked(const OutputPowerRequest* request = nullptr);
    power_model::Load channel_power_locked(uint8_t ch) const;
    OutputPowerDiagnostics capture_power_locked() const;
    void publish_power_locked(OutputPowerDiagnostics snapshot, bool confirmed);
    BlackoutResult blackout_locked();

    DeviceConfig power_cfg_{};
    AddressableDriver pixels_;
    // Polling diagnostics over Wi-Fi must not race a frame update on core 1.
    template<class Reader>
    auto read_locked(Reader read) const -> decltype(read()) {
        if (!mutex_) return read();
        auto* self = const_cast<OutputController*>(this);
        self->lock();
        auto snapshot = read();
        self->unlock();
        return snapshot;
    }

    PwmDriver pwm_;
    SemaphoreHandle_t mutex_ = nullptr;
    // Only the final GPIO enable and immediate stop latch share this short
    // critical section. Never hold it across I2C, RMT, or a blocking mutex.
    portMUX_TYPE safety_gate_mux_ = portMUX_INITIALIZER_UNLOCKED;
    std::atomic<uint32_t> estop_generation_{0};

    CommitObserver commit_observer_{};

    std::atomic<bool> output_enabled_{true};
    std::atomic<bool> estop_latched_{false};
    std::atomic<bool> topology_valid_{true};
    std::atomic<uint32_t> topology_generation_{0};
    OutputTopologySnapshot last_known_good_snapshot_{};
    std::atomic<OutputFaultDomain> last_fault_domain_{OutputFaultDomain::None};

    std::atomic<uint32_t> topology_reconfigure_attempts_{0};
    std::atomic<uint32_t> topology_reconfigure_failures_{0};
    std::atomic<uint32_t> topology_rollbacks_{0};
    std::atomic<uint32_t> topology_rollback_failures_{0};

    std::atomic<uint32_t> output_lock_max_wait_us_{0};
    std::atomic<uint32_t> output_lock_contentions_{0};
    std::atomic<uint32_t> lifecycle_max_us_{0};
    std::atomic<uint32_t> reconfigure_max_us_{0};

    std::atomic<bool> pwm_available_{false};
    std::atomic<uint32_t> failed_commit_count_{0};
    std::atomic<esp_err_t> last_commit_error_{ESP_OK};
    std::atomic<uint32_t> last_commit_time_ms_{0};

    BlackoutResult last_blackout_result_{};
    OutputCommitMetrics commit_metrics_{};
    OutputPowerDiagnostics power_diagnostics_{};

#if defined(CONFIG_LUMIGRID_ENABLE_RUNTIME_TESTS) && CONFIG_LUMIGRID_ENABLE_RUNTIME_TESTS
public:
    void enable_test_mode() { test_mode_.store(true, std::memory_order_release); }
    void set_mock_failure_injections(uint32_t count) {
        mock_failure_injections_ = count;
    }
    void set_mock_pixel_failure(bool fail) { mock_pixel_failure_.store(fail, std::memory_order_release); }
    void set_mock_pwm_failure(bool fail) { mock_pwm_failure_.store(fail, std::memory_order_release); }
    void enforce_power_guard_for_test() {
        lock();
        enforce_power_guard_locked();
        unlock();
    }
private:
    std::atomic<bool> test_mode_{false};
    std::atomic<uint32_t> mock_failure_injections_{0};
    std::atomic<bool> mock_pixel_failure_{false};
    std::atomic<bool> mock_pwm_failure_{false};
#endif
};

} // namespace lg
