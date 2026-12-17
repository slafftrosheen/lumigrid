#pragma once
#include <cstdint>

namespace lg {

/// Authoritative hardware output capabilities (single source of truth).
/// Owned by output hardware specifications, shared with configuration schemas.
struct OutputCapabilities {
#if defined(LUMIGRID_MINI_M1)
    static constexpr uint8_t kRmtLanes = 1;
    static constexpr uint8_t kPwmChannels = 1;
    static constexpr const char* kPwmBackend = "ledc";
#elif defined(LUMIGRID_REV_E)
    static constexpr uint8_t kRmtLanes = 5;
    static constexpr uint8_t kPwmChannels = 5;
    static constexpr const char* kPwmBackend = "ledc";
#else
    static constexpr uint8_t kRmtLanes = 8;
    static constexpr uint8_t kPwmChannels = 8;
    static constexpr const char* kPwmBackend = "pca9685";
#endif
};

} // namespace lg
