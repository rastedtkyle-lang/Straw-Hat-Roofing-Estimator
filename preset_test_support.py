"""Offline Supabase test double only; never used by the application."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock

DEFAULT_ROW = dict(id='preset-1', name='Test preset', bundles_per_square=3,
    shingles_price=39.50, ridge_cap_price=87.50, starter_price=79.50,
    ice_water_price=77.50, underlayment_price=77.50, hidden_valley_price=74.50,
    w_valley_price=44.50, shingle_nails_price=35.0, cap_staples_price=50.0,
    staples_price=12.0, wet_patch_price=12.0, delivery_price=150.0,
    drip_edge_price=12.0, step_flashing_price=.58, ridge_hip_nails_price=2.50,
    sheathing_price=13.0, misc_roof_penetrations_price=None)


class FakeSupabase:
    def __init__(self, rows=None, editor=False):
        self.rows = deepcopy([DEFAULT_ROW] if rows is None else rows)
        self.writes = []
        self.error = None
        self.user = SimpleNamespace(app_metadata={'can_manage_material_presets': editor}, user_metadata={})
        self.auth = MagicMock()
        self.auth.get_user.side_effect = lambda: SimpleNamespace(user=self.user)
        self.auth.sign_out.side_effect = lambda: setattr(self, 'user', None)

    def table(self, name):
        assert name == 'material_presets'
        return Query(self)


class Query:
    def __init__(self, client):
        self.client = client
        self.action = 'select'
        self.filters = []

    def select(self, columns):
        assert columns == '*'
        return self

    def insert(self, payload):
        self.action, self.payload = 'insert', deepcopy(payload)
        return self

    def update(self, payload):
        self.action, self.payload = 'update', deepcopy(payload)
        return self

    def eq(self, key, value):
        self.filters.append((key, value))
        return self

    def is_(self, key, value):
        assert value == 'null'
        return self.eq(key, None)

    def execute(self):
        if self.client.error:
            raise self.client.error
        rows = [r for r in self.client.rows if all(r.get(k) == v for k, v in self.filters)]
        if self.action == 'insert':
            row = dict(self.payload, id=f'new-{len(self.client.rows)+1}')
            self.client.rows.append(row)
            rows = [row]
        elif self.action == 'update':
            for row in rows:
                row.update(self.payload)
        if self.action != 'select':
            self.client.writes.append((self.action, self.payload, self.filters))
        return SimpleNamespace(data=deepcopy(rows))
