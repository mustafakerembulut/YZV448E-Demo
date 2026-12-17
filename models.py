"""The two anomaly models. Each one is a handful of numbers, so it travels as one JSON message.

    v1  fixed limits   every sensor has one allowed range
    v2  load-aware     predicts temperature and vibration from motor current

score() returns 1.0 at the alarm line, whatever the model.

Why JSON and not pickle? Unpickling runs code chosen by whoever sent the message.
"""
import json
import math

NAMES = {"current_a": ("current", "A"), "temperature_c": ("temperature", "C"),
         "vibration_mm_s": ("vibration", "mm/s")}


def load_model(payload):
    """Parse and check a model message. Raises ValueError if anything looks wrong."""
    try:
        model = json.loads(payload)
        str(model["version"])
        if model["kind"] == "limits":
            for low, high in model["limits"].values():
                if not low < high:
                    raise ValueError("a lower limit is above its upper limit")
        elif model["kind"] == "load-aware":
            for part in model["predicts"].values():
                numbers = [part["slope"], part["intercept"], part["margin"]]
                if not all(math.isfinite(n) for n in numbers) or part["margin"] <= 0:
                    raise ValueError("a coefficient is not usable")
        else:
            raise ValueError(f"unknown kind of model: {model['kind']}")
        score(model, {"current_a": 8.0, "temperature_c": 50.0, "vibration_mm_s": 2.5})  # smoke test
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise ValueError(f"{type(error).__name__}: {error}") from error
    return model


def score(model, reading):
    """Return (score, reason). Above 1.0 means anomaly, and the reason names the worst sensor."""
    results = []
    if model["kind"] == "limits":
        for sensor, (low, high) in model["limits"].items():
            value = reading[sensor]
            middle, half = (low + high) / 2, (high - low) / 2
            limit = high if value > middle else low
            results.append((abs(value - middle) / half, sensor, value, f"limit is {limit:.1f}"))
    else:
        for sensor, part in model["predicts"].items():
            value = reading[sensor]
            expected = part["slope"] * reading[model["from"]] + part["intercept"]
            results.append((abs(value - expected) / part["margin"], sensor, value,
                            f"expected {expected:.1f} at this load"))
    worst, sensor, value, why = max(results)
    name, unit = NAMES[sensor]
    return worst, f"{name} {value:.1f} {unit}, {why}"
