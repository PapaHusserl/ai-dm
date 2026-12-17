from ai_dm.content import summon_scale


class ContentRegistry:
    def __init__(self, items, monster_scope=None):
        # items: {вид: {id: модель}}; monster_scope -- монстры пака для рассказчика (None -- все)
        self._items = items
        self.monster_scope = monster_scope
        # последний реестр с сюжетными предметами мира, собранный от этого: ключ каталога и реестр
        self.overlay_key = None
        self.overlay = None
        self._scaled = {}

    def get(self, kind, id):
        if kind == "monster" and summon_scale.is_scaled(id):
            # статблок призыва под круг и заклинателя (К9.6б) собирается по первому запросу;
            # в ids/all не попадает
            if id not in self._scaled:
                base = self._items[kind][summon_scale.base_of(id)]
                self._scaled[id] = summon_scale.build(base, id)
            return self._scaled[id]
        return self._items[kind][id]

    def has(self, kind, id):
        if kind == "monster" and summon_scale.is_scaled(id):
            base = self._items.get(kind, {}).get(summon_scale.base_of(id))
            return base is not None and base.summon is not None and summon_scale.well_formed(id)
        return id in self._items.get(kind, {})

    def ids(self, kind):
        return sorted(self._items[kind])

    def narrator_monster_ids(self):
        # id монстров для рассказчика: монстры пака или все; реестр (ids/has/get) остаётся полным
        # блоки призывов (К9.6б) -- не враги: без бонуса атаки и СЛ заклинателя
        own = {k for k, m in self._items["monster"].items() if m.summon is None}
        if not self.monster_scope:
            return sorted(own)
        return sorted(set(self.monster_scope) & own)

    def all(self, kind):
        return [self._items[kind][id] for id in self.ids(kind)]

    def with_items(self, extra):
        # новый реестр: копия текущего + extra {вид: [модели]}, исходный не меняется
        items = {kind: dict(content) for kind, content in self._items.items()}
        for kind, models in extra.items():
            for model in models:
                items.setdefault(kind, {})[model.id] = model
        return ContentRegistry(items, self.monster_scope)

    def subclasses_of(self, class_id):
        return [s for s in self.all("subclass") if s.class_id == class_id]
