#pragma once
#include <cstdint>
#include <initializer_list>
#include "driver/gpio.h"

namespace lg::board {

// GPIO25 drives the hardware inhibit on Rev E and PCA /OE on earlier boards. /OE is active-low and must be held HIGH until the
// PWM driver has completed initialization and written a known-safe frame.
constexpr gpio_num_t kPcaOe = GPIO_NUM_25;
constexpr gpio_num_t kI2cSda = GPIO_NUM_21;
constexpr gpio_num_t kI2cScl = GPIO_NUM_22;
// PCA9685 A0/A2/A4 tied HIGH; A1/A3/A5 tied LOW.
// 0x40 + 0x01 + 0x04 + 0x10 = 0x55.
constexpr uint8_t kPcaAddress = 0x55;

// Addressable outputs: one RMT TX channel per physical line.
constexpr gpio_num_t kAledPins[] = {
    GPIO_NUM_16,
#ifndef LUMIGRID_MINI_M1
    GPIO_NUM_4,
    GPIO_NUM_17,
    GPIO_NUM_18,
    GPIO_NUM_19,
#endif
#ifndef LUMIGRID_REV_E
    GPIO_NUM_23,
    GPIO_NUM_26,
    GPIO_NUM_27
#endif
};

constexpr uint8_t kAledCount = sizeof(kAledPins) / sizeof(kAledPins[0]);
#ifdef LUMIGRID_REV_E
constexpr gpio_num_t kPwmPins[] = {GPIO_NUM_23
#ifndef LUMIGRID_MINI_M1
    , GPIO_NUM_26, GPIO_NUM_27, GPIO_NUM_32, GPIO_NUM_33
#endif
};
constexpr uint8_t kPwmCount = sizeof(kPwmPins) / sizeof(kPwmPins[0]);
constexpr bool pins_unique() {
    uint64_t used = 0;
    for (auto pin : {kPcaOe, kI2cSda, kI2cScl, GPIO_NUM_13, GPIO_NUM_14}) used |= 1ULL << pin;
    for (auto pin : kAledPins) {
        if (used & (1ULL << pin)) return false;
        used |= 1ULL << pin;
    }
    for (auto pin : kPwmPins) {
        if (used & (1ULL << pin)) return false;
        used |= 1ULL << pin;
    }
    return true;
}
static_assert(pins_unique(), "Output pins must not overlap the shield or inhibit");
#else
constexpr uint8_t kPwmCount = 8;
#endif

static_assert((sizeof(kAledPins) / sizeof(kAledPins[0])) == kAledCount,
              "Addressable output pin map must match advertised lane count");
static_assert(kPcaOe != kI2cSda && kPcaOe != kI2cScl,
              "PCA9685 /OE must not alias the I2C bus");

struct BoardSafetyCapabilities {
    static constexpr bool kPhysicalEstopInput = false;
    static constexpr bool kAddressablePowerGate = false;
    static constexpr bool kPwmOutputEnable = true;
};

} // namespace lg::board
