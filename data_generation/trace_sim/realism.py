"""Seed-independent response curves for the realistic batch profile."""
import math


def leak_strength(severity):
    """Extra leak rate (s^-1). Mild leaks straddle the seal threshold once
    attempt-to-attempt seal variation is applied; severe leaks plateau higher.
    The curve is synthetic and must not be interpreted as hardware calibration.
    """
    return .56 + 2.6 * (max(0., severity - .2) / .8) ** 1.2


def ramp_fraction(now, start, end, ramp_s=15.):
    """Smooth onset/recovery wholly inside the labeled interval (seconds)."""
    width = min(ramp_s, (end - start) / 2.)
    if width <= 0 or now <= start or now >= end:
        return 0.
    x = min(1., (now-start)/width, (end-now)/width)
    return x*x*(3.-2.*x)


def effective_leak(now, profile, variation=0., benign_excess=0.):
    """Time-varying leak rate, plus independent benign seal imperfections."""
    extra = 0.
    if profile is not None:
        start, end, severity = profile
        extra = ramp_fraction(now, start, end) * max(0., leak_strength(severity)+variation)
    return .02 + extra + benign_excess
