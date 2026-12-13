"""Educational pricing for a Bermudan issuer-callable note and CMS coupons."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class CallableNote:
    notional: float = 1_000_000
    years: int = 5
    coupon: float = 0.05
    frequency: int = 1
    first_call: int | None = 2
    calls_per_year: int = 1
    call_price: float = 1.0
    zero_1y: float = 0.04
    zero_10y: float = 0.045
    volatility: float = 0.01
    mean_reversion: float = 0.03


@dataclass(frozen=True)
class NoteValue:
    straight: float
    callable: float
    fit_error: float


def price_note(note, steps_per_year=12, rate_shift=0.0):
    """Fit a Hull–White tree to input discount factors, then price by backward induction.

    The centered short rate follows an OU process. Each trinomial transition
    matches its conditional mean and variance. A deterministic layer shift fits
    the target curve using Arrow–Debreu state prices.
    """
    if steps_per_year % note.frequency or note.frequency % note.calls_per_year:
        raise ValueError("Coupon and call dates must align with the lattice.")
    dt = 1 / steps_per_year
    steps = note.years * steps_per_year
    times = np.arange(1, steps + 1) * dt
    zero_rates = np.interp(times, (1, 10), (note.zero_1y, note.zero_10y)) + rate_shift
    targets = np.exp(-zero_rates * times)
    coupon_steps = steps_per_year // note.frequency
    call_steps = steps_per_year // note.calls_per_year
    coupon = note.notional * note.coupon / note.frequency
    straight = coupon * targets[coupon_steps - 1::coupon_steps].sum() + note.notional * targets[-1]

    a = note.mean_reversion
    decay = np.exp(-a * dt)
    variance = note.volatility**2 * (-np.expm1(-2 * a * dt) / (2 * a) if a else dt)
    spacing = np.sqrt(3 * variance)
    nodes = np.array([0])
    state_prices = np.array([1.0])
    layers = []
    fit_error = 0.0

    for target in targets:
        mean = nodes * decay
        center = np.rint(mean).astype(int)
        offset = mean - center
        second_moment = 1 / 3 + offset**2
        probabilities = np.stack(((second_moment - offset) / 2,
                                  1 - second_moment, (second_moment + offset) / 2), axis=1)
        children = center[:, None] + np.array([-1, 0, 1])
        discounts = np.exp(-nodes * spacing * dt)
        discounts *= target / np.dot(state_prices, discounts)
        children -= children.min()
        next_prices = np.bincount(
            children.ravel(),
            weights=((state_prices * discounts)[:, None] * probabilities).ravel(),
        )
        layers.append((children, probabilities, discounts))
        nodes = np.arange(center.min() - 1, center.max() + 2)
        state_prices = next_prices
        fit_error = max(fit_error, abs(state_prices.sum() - target))

    values = np.full(len(nodes), note.notional + coupon)
    first_call_step = None if note.first_call is None else note.first_call * steps_per_year
    for step in range(steps - 1, -1, -1):
        children, probabilities, discounts = layers[step]
        values = discounts * np.sum(probabilities * values[children], axis=1)
        if first_call_step is not None and step >= first_call_step and step % call_steps == 0:
            values = np.minimum(values, note.call_price * note.notional)
        if step and step % coupon_steps == 0:
            values += coupon

    return NoteValue(float(straight), float(values[0]), float(fit_error))


def cms_coupon(long_rate, short_rate, multiplier, floor, cap):
    """Annual coupon with all rates in consistent units."""
    if floor > cap:
        raise ValueError("The floor must be at or below the cap.")
    return np.clip(multiplier * (np.asarray(long_rate) - short_rate), floor, cap)
