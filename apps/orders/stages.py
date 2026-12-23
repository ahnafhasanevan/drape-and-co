"""The four shipping stages, with the wording each side of the shop sees."""
from typing import NamedTuple

from .models import DeliveryState, PaymentState


class Stage(NamedTuple):
    state: str
    title: str
    staff_label: str
    customer_note: str

    @property
    def customer_label(self):
        return DeliveryState(self.state).label


STAGES = (
    Stage(DeliveryState.CONFIRMED, "Order Placement", "Order Received & Validated",
          "We have your payment and are preparing your lungis."),
    Stage(DeliveryState.PACKED, "Carrier Handoff", "Ready for Pickup / Manifested",
          "Your parcel is packed and waiting for the courier to collect it."),
    Stage(DeliveryState.OUT_FOR_DELIVERY, "Final Mile", "Last-Mile Dispatch",
          "The courier is bringing your parcel to you."),
    Stage(DeliveryState.DELIVERED, "Completion", "Proof of Delivery (POD) & Settlement",
          "Your parcel has been delivered."),
)
STAFF_LABELS = {DeliveryState.PENDING: DeliveryState.PENDING.label, **{stage.state: stage.staff_label for stage in STAGES}}
# A few older orders keep an extra history entry from the earlier wording.
RETIRED_LABELS = {"shipped": "Shipped (retired step)"}


def staff_label(state):
    return STAFF_LABELS.get(state) or RETIRED_LABELS.get(state, state)


def next_stage(order):
    if order.payment_state != PaymentState.PAID:
        return None
    position = stage_number(order)
    return STAGES[position] if position < len(STAGES) else None


def stage_number(order):
    """How many stages the order has reached, from 0 (unpaid) to 4 (delivered)."""
    if order.payment_state != PaymentState.PAID:
        return 0
    return next((number for number, stage in enumerate(STAGES, 1) if stage.state == order.delivery_state), 0)


def stage_steps(order, events=()):
    """Describe every stage for a tracker or menu. Events supply the time each one was reached."""
    reached = stage_number(order)
    times = {event.state: event.created_at for event in events}
    steps = []
    for number, stage in enumerate(STAGES, 1):
        if number < reached or (number == reached == len(STAGES)):
            status = "done"
        elif number == reached:
            status = "current"
        else:
            status = "upcoming"
        steps.append({
            "number": number, "stage": stage, "status": status, "time": times.get(stage.state),
            "is_next": reached > 0 and number == reached + 1,
        })
    return steps
