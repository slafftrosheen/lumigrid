"""Exercise an isolated Rev E bench unit over Wi-Fi. Read-only unless --bench is explicit."""
import argparse
import http.client
import json
import os
import time

PINS = {0:16, 1:4, 2:17, 3:18, 4:19, 8:23, 9:26, 10:27, 11:32, 12:33}
EFFECT = "hardware_coexistence"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def preflight(cfg, d):
    channels = {c["index"]: c for c in cfg["channels"] if c["present"]}
    require({i:c["gpio"] for i,c in channels.items()} == PINS, "Wrong board pin map")
    require(all(c["enabled"] for c in channels.values()), "Enable all ten outputs first")
    require(all(0 < channels[i]["addressable"]["pixels"] <= 256 for i in range(5)),
            "Configure all five pixel counts first")
    r, p = d["rmt"], d["pwm"]
    require((p["backend"], p["channels"], p["pwmHz"], p["initCore"]) == ("ledc", 5, 1000, 1)
            and len(p["duty12"]) == 5 and p["available"] and p["healthy"] and not p["recoveryRequired"],
            "LEDC setup or health failure")
    require((r["core"], r["priority"], r["activeLanes"]) == (1, 3, 5) and r["iramSafe"]
            and [l["lane"] for l in r["lanes"]] == list(range(5)) and d["output"]["topologyValid"],
            "RMT setup failure")
    return [channels[i]["addressable"]["pixels"] for i in range(5)]


def check(before, d):
    p, r = d["pwm"], d["rmt"]
    require(p["oeEnabled"] and p["healthy"] and not p["recoveryRequired"], "PWM inhibited or faulted")
    require(d["output"]["topologyGeneration"] == before["output"]["topologyGeneration"], "Topology changed")
    for group, counters in [("pwm", ("transactionFailures", "commitFailures")),
                            ("rmt", ("failedFrames", "deadlineNearMisses")), ("frame", ("deadlineMisses",))]:
        for key in counters:
            require(d[group][key] == before[group][key], f"{group}.{key} changed")
    for i, lane in enumerate(r["lanes"]):
        old = before["rmt"]["lanes"][i]
        for key in ("completionMismatches", "symbolMismatches", "submitFailures", "waitTimeouts", "otherFailures"):
            require(lane[key] == old[key], f"A{i+1} {key} changed")
        require(lane["lastExpectedSymbols"] == lane["lastActualSymbols"] > 0, f"A{i+1} symbol mismatch")
        require(lane["submissions"] - old["submissions"] == lane["completed"] - old["completed"]
                == lane["txDoneCallbacks"] - old["txDoneCallbacks"], f"A{i+1} incomplete transfer")
    require(len(p["duty12"]) == 5 and all(0 <= v <= 4095 for v in p["duty12"]), "Invalid duty readings")


def run(api, bench):
    first = api("diagnostics/output")
    print("Rev E preflight OK, pixels per lane", preflight(api("config"), first))
    if not bench:
        print("Read-only check. No outputs commanded.")
        return
    status = api("factory/status")
    require(not status["testActive"] and not status["autoLoop"], "Stop the existing test first")
    try:
        require(api("factory/effect", {"effect": EFFECT, "durationMs": 30000, "brightness": 16})["accepted"],
                "Command rejected")
        time.sleep(1)
        initial = api("diagnostics/output")
        check(first, initial)
        start = time.monotonic()
        distinct = [set() for _ in range(5)]
        count = 0
        while time.monotonic() - start < 24:
            s = api("factory/status")
            require(s["effect"] == EFFECT and s["testActive"] and s["outputsEnabled"], "Test inactive")
            d = api("diagnostics/output")
            check(first, d)
            for values, duty in zip(distinct, d["pwm"]["duty12"]):
                values.add(duty)
            count += 1
            time.sleep(0.1)
        frames = [l["completed"] - b["completed"] for l,b in zip(d["rmt"]["lanes"],initial["rmt"]["lanes"])]
        writes = d["pwm"]["transactions"] - initial["pwm"]["transactions"]
        changes = [len(v) for v in distinct]
        print("Samples", count, "completed frames", frames, "PWM writes", writes, "distinct duties", changes)
        require(count >= 20 and len(frames) == 5 and min(frames) >= 240 and len(set(frames)) == 1
                and writes >= 240 and min(changes) >= 5, "Insufficient activity")
    finally:
        require(api("factory/abort", {})["accepted"], "Blackout rejected")
        for _ in range(10):
            time.sleep(0.2)
            if not api("factory/status")["testActive"] and not api("diagnostics/output")["pwm"]["oeEnabled"]:
                break
        else:
            raise RuntimeError("Blackout unconfirmed. Disconnect bench loads.")
    print("PASS concurrent output telemetry. Check the physical waveforms separately.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="Isolated bench node IP or hostname without URL scheme")
    parser.add_argument("--bench", action="store_true", help="Drive all outputs for up to 30 s, then request blackout")
    args = parser.parse_args()
    token = os.environ.get("LUMIGRID_TOKEN")
    require(token, "Set LUMIGRID_TOKEN to an installer session token on an isolated network")
    def api(path, body=None):
        conn = http.client.HTTPConnection(args.host, timeout=3)
        try:
            conn.request("GET" if body is None else "POST", "/api/v1/" + path,
                         None if body is None else json.dumps(body),
                         {"Authorization":"Bearer " + token, "Content-Type":"application/json"})
            res = conn.getresponse()
            require(200 <= res.status < 300, f"{path} returned HTTP {res.status}")
            return json.loads(res.read())
        finally:
            conn.close()
    run(api, args.bench)


if __name__ == "__main__":
    main()

