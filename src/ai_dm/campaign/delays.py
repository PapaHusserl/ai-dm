from ai_dm.core.clock import DAY
from ai_dm.state.triggers import TimeAfter
from ai_dm.state.world import Notice

# относительный срок «через N дней» (Р3.8): ставится при вводе владельца в мир
RUMOR_TEMPLATE = "Ходят слухи: скоро даст о себе знать — {name}."


def arm_delays(world, owners) -> None:
    # срок now + N дней, триггер активен, слух за день до срока;
    # delay_days гасится -- повтор без изменений
    now_s = world.clock.now_s
    for owner in owners:
        for trigger in owner.opportunity:
            days = trigger.delay_days
            if days is None:
                continue
            trigger.if_ = TimeAfter(seconds=now_s + days * DAY)
            trigger.state = "active"
            trigger.delay_days = None
            world.notices.append(
                Notice(
                    id=f"delay_{owner.id}_{trigger.id}_{now_s}",
                    at_s=now_s,
                    deliver_at_s=now_s + max(days - 1, 0) * DAY,
                    visibility="rumor",
                    text=RUMOR_TEMPLATE.format(name=owner.name),
                    refs=[owner.id],
                )
            )
