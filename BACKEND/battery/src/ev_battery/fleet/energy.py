from datetime import timedelta
from decimal import Decimal, ROUND_CEILING

from .schemas import ChargePoint, Feasibility, Route, ScheduledLeg, Window


def plan_energy(task: Window, route: Route, pack, consumption: Decimal, charger: ChargePoint | None):
    """Schedule certified fixture legs, checking arrival energy before computing charge."""
    full = pack["full_kwh"]
    if full is None:
        full = pack["nominal_kwh"] * pack["soh_fraction"]
    remaining = full * pack["soc_fraction"]
    reserve = full * pack["reserve_fraction"]
    ceiling = full * pack["charge_ceiling_fraction"]
    start_energy = remaining
    usage = [Decimal(leg.distance_m) / 1000 * consumption for leg in route.legs]
    clock = task.starts_at + timedelta(minutes=task.pickup_service_min)
    if remaining < reserve:
        return Feasibility(status="BLOCKED", reasons=["START_BELOW_RESERVE"], starts_at=task.starts_at,
                           start_kwh=float(start_energy), reserve_kwh=float(reserve), energy_source=pack["source"])
    results = []
    reasons = []
    for index, (leg, spent) in enumerate(zip(route.legs, usage, strict=True)):
        at_charger = index == 0 and charger is not None
        clock += timedelta(seconds=leg.duration_s)
        arrived = clock
        arrival_energy = remaining - spent
        remaining = arrival_energy
        charged = Decimal(0)
        charge_seconds = 0
        if arrival_energy < reserve:
            reasons.append("RESERVE_AT_CHARGER" if at_charger else "RESERVE_AT_DELIVERY")
        elif at_charger:
            required = usage[index + 1] + reserve
            charged = max(Decimal(0), min(ceiling, required) - arrival_energy)
            power = Decimal(str(charger.effective_power_kw))
            charge_seconds = int((charged / power * 3600).to_integral_value(rounding=ROUND_CEILING))
            remaining += charged
            clock += timedelta(seconds=charge_seconds)
        else:
            clock += timedelta(minutes=task.delivery_service_min)
        results.append(ScheduledLeg(**leg.model_dump(), arrives_at=arrived, departs_at=clock,
                                    consumed_kwh=float(spent), arrival_kwh=float(arrival_energy),
                                    departure_kwh=float(remaining), charged_kwh=float(charged),
                                    charge_seconds=charge_seconds, stop_kind="CHARGE" if at_charger else "DELIVERY"))
        if reasons:
            break
    if clock > task.ends_at:
        reasons.append("OUTSIDE_TASK_WINDOW")
    return Feasibility(status="BLOCKED" if reasons else "FEASIBLE", reasons=reasons,
                       starts_at=task.starts_at, finishes_at=clock, start_kwh=float(start_energy),
                       reserve_kwh=float(reserve), energy_source=pack["source"], legs=results)
