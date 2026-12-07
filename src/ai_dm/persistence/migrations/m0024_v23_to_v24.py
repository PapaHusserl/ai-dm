import copy


def migrate_v23_to_v24(data: dict, context=None) -> dict:
    # схема v24: мечта и ближние цели НПС, сезон, бриф главы, Trigger.delay_days (Р3.1);
    # поля с default, данных не меняет
    return copy.deepcopy(data)
