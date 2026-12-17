"""Compile Rev E production output code against recording ESP-IDF boundaries."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile
import textwrap

from test_output_drivers import HOST_HEADERS

ROOT = Path(__file__).resolve().parents[1]
LEDC = """
#include "esp_err.h"
#include <cassert>
#include <cstdint>
using ledc_channel_t = unsigned;
enum { LEDC_HIGH_SPEED_MODE, LEDC_TIMER_0, LEDC_TIMER_12_BIT, LEDC_USE_APB_CLK, LEDC_INTR_DISABLE };
struct ledc_timer_config_t { int speed_mode, duty_resolution, timer_num, freq_hz, clk_cfg; };
struct ledc_channel_config_t { int gpio_num, speed_mode; unsigned channel; int intr_type, timer_sel, duty; };
namespace host_ledc {
    inline int pins[5]{};
    inline unsigned duties[5]{}, next[5]{};
    inline int fail_channel = -1;
}
inline int ledc_timer_config(const ledc_timer_config_t* c) {
    assert(c->speed_mode == LEDC_HIGH_SPEED_MODE && c->timer_num == LEDC_TIMER_0 &&
           c->clk_cfg == LEDC_USE_APB_CLK && c->duty_resolution == LEDC_TIMER_12_BIT && c->freq_hz == 1000);
    return ESP_OK;
}
inline int ledc_channel_config(const ledc_channel_config_t* c) {
    assert(c->channel < 5 && !c->duty && c->timer_sel == LEDC_TIMER_0);
    host_ledc::pins[c->channel] = c->gpio_num;
    return ESP_OK;
}
inline int ledc_set_duty(int, unsigned i, unsigned duty) {
    assert(i < 5 && duty <= 4095);
    host_ledc::next[i] = duty;
    return ESP_OK;
}
inline int ledc_update_duty(int, unsigned i) {
    assert(i < 5);
    if (int(i) == host_ledc::fail_channel) return ESP_FAIL;
    host_ledc::duties[i] = host_ledc::next[i];
    return ESP_OK;
}
inline unsigned ledc_get_duty(int, unsigned i) { return host_ledc::duties[i]; }
"""


def main():
    headers = dict(HOST_HEADERS)
    headers["driver/ledc.h"] = LEDC
    headers["driver/rmt_tx.h"] = headers["driver/rmt_tx.h"].replace(
        "inline unsigned creates", "inline unsigned max_pending = 0; inline unsigned creates"
    ).replace("++c->pending;", """++c->pending;
        unsigned active = 0;
        for (auto* ch : host_rmt::channels) active += ch->pending != 0;
        host_rmt::max_pending = std::max(host_rmt::max_pending, active);""")
    with tempfile.TemporaryDirectory(prefix="lg-reve-") as directory:
        tmp = Path(directory)
        for name, body in headers.items():
            f = tmp / name
            f.parent.mkdir(parents=True, exist_ok=True)
            names = ", ".join(f"GPIO_NUM_{i} = {i}" for i in range(40))
            f.write_text("#pragma once\n" + textwrap.dedent(body.replace("GPIO_ENUM_VALUES", names)), encoding="utf-8")
        exe = tmp / ("rev-e.exe" if os.name == "nt" else "rev-e")
        cmd = [os.environ.get("CXX", "g++"), *shlex.split(os.environ.get("CXXFLAGS", "")),
               "-std=c++17", "-O1", "-pthread", "-DLUMIGRID_REV_E=1", "-I", str(tmp)]
        if os.environ.get("TEST_MINI_M1") == "1":
            cmd.append("-DLUMIGRID_MINI_M1=1")
        for name in ("board", "output", "config", "factory", "signage", "certification"):
            cmd += ["-I", str(ROOT / "components" / name / "include")]
        sources = ["test/rev_e_test.cpp", "components/board/BoardOutputSafety.cpp",
                   "components/factory/FactoryEffects.cpp"]
        sources += ["components/output/" + name + ".cpp" for name in
                    ("OutputController", "LedcDriver", "ParallelRmtDriver", "AddressableDriver")]
        subprocess.run(cmd + sources + ["-o", str(exe)], cwd=ROOT, check=True)
        subprocess.run([str(exe)], check=True, timeout=60)


if __name__ == "__main__":
    main()
