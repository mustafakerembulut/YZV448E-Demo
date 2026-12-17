"""A simulated water pump. This is the only fake part of the demo.

Motor current, temperature and vibration all rise and fall with the pump's load,
so on a healthy pump the three readings always move together.
"""
import math
import random

# Some pumps work harder than others.
LOAD_RANGE = {"pump-01": (0.60, 0.95), "pump-02": (0.15, 0.45), "pump-03": (0.35, 0.75)}

# What each fault adds to (temperature, vibration).
FAULTS = {
    "none": (0.0, 0.0),
    "overheat": (35.0, 0.0),   # obvious: temperature leaves its normal range
    "bearing": (3.0, 1.5),     # subtle: too much vibration for this load, but still "in range"
}


class Pump:
    def __init__(self, name, seed=None):
        self.low, self.high = LOAD_RANGE.get(name, (0.35, 0.75))     # any new pump works too
        self.random = random.Random(seed)
        self.step = self.random.randrange(90)
        self.fault = "none"
        self.extra_temp = self.extra_vib = 0.0

    def read(self):
        """Return the next reading. Load follows a slow wave that repeats every 90 readings."""
        self.step += 1
        wave = 0.5 + 0.5 * math.sin(2 * math.pi * self.step / 90)
        load = self.low + (self.high - self.low) * wave

        # A fault builds up (and clears) over a few readings instead of jumping.
        temp_target, vib_target = FAULTS[self.fault]
        self.extra_temp += 0.5 * (temp_target - self.extra_temp)
        self.extra_vib += 0.5 * (vib_target - self.extra_vib)

        noise = self.random.gauss
        return {
            "current_a": round(4 + 8 * load + noise(0, 0.18), 2),
            "temperature_c": round(35 + 30 * load + self.extra_temp + noise(0, 0.9), 1),
            "vibration_mm_s": round(1 + 3 * load + self.extra_vib + noise(0, 0.13), 2),
        }
