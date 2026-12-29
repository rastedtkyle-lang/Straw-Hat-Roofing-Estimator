"""Preset persistence, authorization, management UI, and estimate integration."""
import base64
import json
import math
import unittest
from copy import deepcopy
from unittest.mock import MagicMock
from types import SimpleNamespace
from material_presets import (PresetError, PresetStore, PRICE_FIELDS, positive_whole_number,
                              bundles_per_square, connect_presets, activate_preset)
from preset_management import render_management
from preset_test_support import DEFAULT_ROW, FakeSupabase
from test_estimator import run_app, State, StopApp


def prices(row):
    return {column: row[column] for _, column, _ in PRICE_FIELDS}


class PresetTests(unittest.TestCase):
    def test_query_diagnostics_expose_code_not_backend_secrets(self):
        class APIError(Exception):
            code = 'PGRST301'
            response = SimpleNamespace(status_code=401)
        error = APIError('Bearer private-token https://private-project.example customer-name')
        error.details = {'apikey': 'private-key'}
        client = FakeSupabase()
        client.error = error
        with self.assertLogs('material_presets', level='ERROR') as logs:
            with self.assertRaises(PresetError):
                PresetStore(client).list_presets()
        output = '\n'.join(logs.output)
        for expected in ['select_material_presets', 'exception=APIError', 'api_code=PGRST301', 'http_status=401', 'versions=']:
            self.assertIn(expected, output)
        for secret in ['private-token', 'private-project', 'customer-name', 'private-key', 'Traceback']:
            self.assertNotIn(secret, output)

    def test_initialization_diagnostics_and_publishable_key_passthrough(self):
        config = {'SUPABASE_URL': ' https://example.supabase.co/ ',
                  'SUPABASE_PUBLISHABLE_KEY': ' sb_publishable_test_placeholder '}
        factory = MagicMock()
        with self.assertLogs('material_presets', level='INFO') as logs:
            connect_presets(config, factory)
        factory.assert_called_once_with('https://example.supabase.co', 'sb_publishable_test_placeholder')
        self.assertIn('initialize_publishable', str(logs.output))
        self.assertNotIn('sb_publishable_test_placeholder', str(logs.output))
        factory.side_effect = RuntimeError('private-key')
        with self.assertLogs('material_presets', level='ERROR') as logs:
            with self.assertRaises(PresetError):
                connect_presets(config, factory)
        self.assertIn('exception=RuntimeError', str(logs.output))
        self.assertNotIn('private-key', str(logs.output))

    def test_project_url_rejects_api_paths_and_embedded_credentials(self):
        factory = MagicMock()
        for suffix in ['/rest/v1', '?apikey=private', '#fragment']:
            with self.assertRaises(PresetError):
                connect_presets({'SUPABASE_URL': 'https://example.supabase.co' + suffix,
                                 'SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_test_placeholder'}, factory)
        with self.assertRaises(PresetError):
            connect_presets({'SUPABASE_URL': 'https://user:private@example.supabase.co',
                             'SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_test_placeholder'}, factory)
        factory.assert_not_called()

    def test_unstructured_error_fields_are_not_logged(self):
        error = RuntimeError('private-message')
        error.code = 'sb_publishable_private'
        error.status_code = 'private-status'
        client = FakeSupabase()
        client.error = error
        with self.assertLogs('material_presets', level='ERROR') as logs:
            with self.assertRaises(PresetError):
                PresetStore(client).list_presets()
        self.assertNotIn('private', str(logs.output))
        self.assertIn('api_code=unavailable', str(logs.output))

    def test_null_and_missing_active_prices_have_separate_validation_diagnostics(self):
        for value, reason in [(None, 'null'), ('bad', 'invalid'), ('missing', 'missing')]:
            row = dict(DEFAULT_ROW, shingles_price=value)
            if reason == 'missing':
                row.pop('shingles_price')
            client = FakeSupabase([row])
            self.assertEqual(PresetStore(client).list_presets(), [row])
            with self.assertLogs('material_presets', level='ERROR') as logs:
                with self.assertRaises(PresetError):
                    activate_preset({}, row)
            self.assertIn('field=shingles_price reason=' + reason, str(logs.output))
            self.assertEqual(client.writes, [])

    def test_optional_nulls_and_zero_prices_are_preserved(self):
        row = dict(DEFAULT_ROW, shingles_price=0, sheathing_price=None,
                   misc_roof_penetrations_price=None, unknown_field=None)
        row['preset_name'] = row.pop('name')
        client = FakeSupabase([row])
        loaded = PresetStore(client).list_presets()[0]
        state = {}
        self.assertEqual(activate_preset(state, loaded), 3)
        self.assertEqual(state['prices']['shingles_material'], 0)
        self.assertEqual(loaded, row)
        self.assertEqual(client.writes, [])

    def test_create_and_reload_from_persistent_backend(self):
        client = FakeSupabase(editor=True)
        original = deepcopy(client.rows)
        for count in [3, 4, 5, 7]:
            with self.subTest(count=count):
                saved = PresetStore(client).save(DEFAULT_ROW, f'Preset {count}', count, prices(DEFAULT_ROW), create=True)
                # A new store reads the backend, not a Python/session-state preset.
                loaded = next(r for r in PresetStore(client).list_presets() if r['id'] == saved['id'])
                self.assertEqual(loaded['bundles_per_square'], count)
                self.assertEqual(prices(loaded), prices(DEFAULT_ROW))
                self.assertEqual(loaded['sheathing_price'], 13)
        self.assertEqual(client.rows[0], original[0])

    def test_required_positive_integer_create_and_edit(self):
        for value in [None, '', ' ', 0, -1, 3.5, '3.5', True, False, float('nan'), float('inf'), 2147483648]:
            for create in [True, False]:
                with self.subTest(value=value, create=create):
                    client = FakeSupabase(editor=True)
                    with self.assertRaises(PresetError):
                        PresetStore(client).save(DEFAULT_ROW, 'Test', value, prices(DEFAULT_ROW), create=create)
                    self.assertEqual(client.writes, [])
        self.assertEqual(positive_whole_number(2147483647), 2147483647)

    def test_edit_patches_only_changed_fields_and_preserves_other_presets(self):
        row = dict(DEFAULT_ROW, hidden_future_price=123.45)
        client = FakeSupabase([row, dict(row, id='other', name='Other')], editor=True)
        before = deepcopy(client.rows)
        PresetStore(client).save(row, row['name'], 5, prices(row))
        self.assertEqual(client.writes[0][1], {'bundles_per_square': 5})
        expected = dict(before[0], bundles_per_square=5)
        self.assertEqual(client.rows, [expected, before[1]])
        edited_prices = prices(expected)
        edited_prices['shingles_price'] = 52.75
        saved = PresetStore(client).save(expected, 'Renamed', 4, edited_prices)
        self.assertEqual(saved['shingles_price'], 52.75)
        self.assertEqual(saved['name'], 'Renamed')
        self.assertEqual(saved['bundles_per_square'], 4)

    def test_legacy_missing_value_defaults_only_on_load(self):
        row = dict(DEFAULT_ROW)
        row.pop('bundles_per_square')
        self.assertEqual(bundles_per_square(row), 3)
        client = FakeSupabase([row], editor=True)
        result, _ = run_app(preset_client=client)
        self.assertEqual(result['shingle_bundles'], 64)
        self.assertEqual(client.writes, [])
        self.assertNotIn('bundles_per_square', client.rows[0])
        PresetStore(client).save(row, row['name'], 3, prices(row))
        self.assertEqual(client.rows[0]['bundles_per_square'], 3)
        with self.assertRaises(PresetError):
            bundles_per_square(dict(row, bundles_per_square=0))

    def test_shingles_3_4_5_and_switching_updates_totals_only_where_expected(self):
        rows = [dict(DEFAULT_ROW, id=f'p{count}', name=f'{count} bundles', bundles_per_square=count)
                for count in [3, 4, 5]]
        client, state = FakeSupabase(rows), State()
        baseline, _ = run_app({'Material preset': 'p3'}, preset_client=client, state=state)
        for count in [4, 5, 3]:
            result, st = run_app({'Material preset': f'p{count}'}, preset_client=client, state=state)
            expected_bundles = {3: 64, 4: 85, 5: 106}[count]
            self.assertEqual(result['shingle_bundles'], expected_bundles)
            self.assertEqual(result['shingle_cost'], expected_bundles * 39.50)
            expected_subtotal = round(baseline['material_subtotal'] + (expected_bundles-64)*39.50, 2)
            self.assertEqual(result['material_subtotal'], expected_subtotal)
            self.assertEqual(result['material_sales_tax'], round(expected_subtotal*.07875, 2))
            self.assertEqual(result['grand_total'], result['labor_total']+result['material_total'])
            self.assertEqual(result['material_cost_total'], result['material_total'])
            for key in ['starter_bundles', 'ridge_cap_bundles', 'shingle_nail_boxes', 'ridge_nail_rolls',
                        'underlayment_rolls', 'ice_water_rolls', 'henry_tubes', 'valley_quantity',
                        'drip_edge_pieces', 'step_flashing_pieces', 'labor_total']:
                self.assertEqual(result[key], baseline[key], key)
            st.write.assert_any_call(f'Shingles: {expected_bundles} bundles — ${expected_bundles*39.50:,.2f}')
            self.assertNotIn('bundles per square', result['proposal_html'].lower())
            self.assertFalse(any(c.args[0] == 'Bundles per square' for c in st.number_input.call_args_list))
            self.assertIn(f"Grand Total: ${result['grand_total']:,.2f}", result['proposal_html'])

    def test_switch_loads_saved_prices_and_clears_temporary_overrides(self):
        client = FakeSupabase([DEFAULT_ROW, dict(DEFAULT_ROW, id='p4', bundles_per_square=4, shingles_price=50)])
        state = State()
        first, _ = run_app({'Shingles / bundle': 99}, preset_client=client, state=state)
        self.assertEqual(first['shingle_cost'], 64*99)
        second, _ = run_app({'Material preset': 'p4'}, preset_client=client, state=state)
        self.assertEqual(second['shingle_cost'], 85*50)
        self.assertEqual(state['shingles_material_price'], 50)
        last, _ = run_app(preset_client=client, state=state)
        self.assertEqual(last['shingle_cost'], 64*39.50)
        self.assertEqual(client.writes, [])

    def test_saved_edits_refresh_active_preset_and_starter_eaves_only(self):
        client, state = FakeSupabase(editor=True), State()
        run_app(preset_client=client, state=state)
        PresetStore(client).save(DEFAULT_ROW, DEFAULT_ROW['name'], 5, prices(DEFAULT_ROW))
        result, _ = run_app({'Rake LF': 999}, preset_client=client, state=state)
        self.assertEqual(result['shingle_bundles'], 106)
        self.assertEqual(result['starter_bundles'], 1)

    def test_unauthorized_users_cannot_write_or_self_assign_role(self):
        client = FakeSupabase()
        client.user.user_metadata['can_manage_material_presets'] = True
        store = PresetStore(client)
        self.assertFalse(store.can_edit())
        for create in [True, False]:
            with self.assertRaises(PresetError):
                store.save(DEFAULT_ROW, 'Test', 4, prices(DEFAULT_ROW), create=create)
        self.assertEqual(client.writes, [])
        client.user.app_metadata['can_manage_material_presets'] = True
        self.assertTrue(store.can_edit())
        client.user.app_metadata['can_manage_material_presets'] = False
        with self.assertRaises(PresetError):
            store.save(DEFAULT_ROW, 'Test', 4, prices(DEFAULT_ROW))
        client.auth.get_user.side_effect = RuntimeError('token expired')
        self.assertFalse(store.can_edit())

    def test_concurrent_edit_is_not_overwritten(self):
        client = FakeSupabase(editor=True)
        client.rows[0]['bundles_per_square'] = 4
        with self.assertRaisesRegex(PresetError, 'may have changed'):
            PresetStore(client).save(DEFAULT_ROW, DEFAULT_ROW['name'], 5, prices(DEFAULT_ROW))
        self.assertEqual(client.rows[0]['bundles_per_square'], 4)

    def test_configuration_and_backend_errors_are_safe(self):
        factory = MagicMock()
        for config in [{}, {'SUPABASE_URL': 'https://example.supabase.co', 'SUPABASE_PUBLISHABLE_KEY': 'sb_secret_do_not_print'}]:
            with self.assertRaises(PresetError) as error:
                connect_presets(config, factory)
            self.assertNotIn('do_not_print', str(error.exception))
        factory.assert_not_called()
        for role, allowed in [('anon', True), ('service_role', False)]:
            encoded = base64.urlsafe_b64encode(json.dumps({'role': role}).encode()).decode().rstrip('=')
            config = {'SUPABASE_URL': 'https://example.supabase.co', 'SUPABASE_PUBLISHABLE_KEY': f'x.{encoded}.y'}
            if allowed:
                connect_presets(config, factory)
            else:
                with self.assertRaises(PresetError):
                    connect_presets(config, factory)
        with self.assertRaises(StopApp):
            run_app(secrets={})
        client = FakeSupabase(editor=True)
        client.error = RuntimeError('secret-url-and-token')
        for action in [lambda: PresetStore(client).list_presets(),
                       lambda: PresetStore(client).save(DEFAULT_ROW, 'Test', 4, prices(DEFAULT_ROW))]:
            with self.assertRaises(PresetError) as error:
                action()
            self.assertNotIn('secret-url-and-token', str(error.exception))

    def test_invalid_prices_names_and_alternate_name_column(self):
        client = FakeSupabase(editor=True)
        for value in [None, -1, float('inf'), 'bad']:
            with self.assertRaises(PresetError):
                PresetStore(client).save(DEFAULT_ROW, 'Test', 3, dict(prices(DEFAULT_ROW), shingles_price=value))
        with self.assertRaises(PresetError):
            PresetStore(client).save(DEFAULT_ROW, ' ', 3, prices(DEFAULT_ROW))
        row = dict(DEFAULT_ROW)
        row['preset_name'] = row.pop('name')
        client = FakeSupabase([row], editor=True)
        saved = PresetStore(client).save(row, 'Alternate', 4, prices(row))
        self.assertEqual(saved['preset_name'], 'Alternate')
        self.assertNotIn('name', saved)

    def test_new_management_form_requires_explicit_count(self):
        client = FakeSupabase(editor=True)
        st = MagicMock()
        st.session_state = State()
        st.button.return_value = False
        st.radio.return_value = 'Create preset'
        st.selectbox.return_value = DEFAULT_ROW['id']
        st.text_input.return_value = 'New preset'
        st.number_input.side_effect = lambda label, **kw: kw['value']
        st.form_submit_button.return_value = True
        render_management(st, PresetStore(client), client.rows)
        call = next(c for c in st.number_input.call_args_list if c.args[0] == 'Bundles per square')
        self.assertIsNone(call.kwargs['value'])
        self.assertEqual(client.writes, [])
        st.error.assert_called_once()
        st.number_input.side_effect = lambda label, **kw: 4 if label == 'Bundles per square' else kw['value']
        render_management(st, PresetStore(client), client.rows)
        self.assertEqual(client.rows[-1]['bundles_per_square'], 4)
        st.rerun.assert_called_once()

    def test_edit_management_form_loads_saved_count(self):
        client = FakeSupabase([dict(DEFAULT_ROW, bundles_per_square=5)], editor=True)
        st = MagicMock()
        st.session_state = State()
        st.button.return_value = False
        st.radio.return_value = 'Edit preset'
        st.selectbox.return_value = DEFAULT_ROW['id']
        st.text_input.side_effect = lambda label, **kw: kw['value']
        st.number_input.side_effect = lambda label, **kw: kw['value']
        st.form_submit_button.return_value = False
        render_management(st, PresetStore(client), client.rows)
        call = next(c for c in st.number_input.call_args_list if c.args[0] == 'Bundles per square')
        self.assertEqual(call.kwargs['value'], 5)
        self.assertEqual(client.writes, [])

    def test_management_without_editor_permission_has_no_save_form(self):
        st = MagicMock()
        st.session_state = State()
        st.form_submit_button.return_value = False
        client = FakeSupabase()
        render_management(st, PresetStore(client), client.rows)
        st.number_input.assert_not_called()
        self.assertEqual(client.writes, [])

    def test_sessions_do_not_share_auth_clients(self):
        first, second = FakeSupabase(editor=True), FakeSupabase()
        state_one, state_two = State(), State()
        run_app(preset_client=first, state=state_one)
        run_app(preset_client=second, state=state_two)
        self.assertIsNot(state_one['_preset_client'], state_two['_preset_client'])
        self.assertTrue(PresetStore(state_one['_preset_client']).can_edit())
        self.assertFalse(PresetStore(state_two['_preset_client']).can_edit())

    def test_editor_login_and_noneditor_rejection(self):
        client = FakeSupabase(editor=True)
        store = PresetStore(client)
        store.sign_in(' editor@example.test ', 'test-password')
        client.auth.sign_in_with_password.assert_called_once_with({'email': 'editor@example.test', 'password': 'test-password'})
        store.sign_out()
        self.assertFalse(store.can_edit())
        client = FakeSupabase()
        with self.assertRaisesRegex(PresetError, 'not authorized'):
            PresetStore(client).sign_in('reader@example.test', 'test-password')
        client.auth.sign_out.assert_called_once()
        self.assertEqual(client.writes, [])

    def test_edit_form_saves_and_reloads_bundle_count(self):
        client = FakeSupabase(editor=True)
        st = MagicMock()
        st.session_state = State()
        st.button.return_value = False
        st.radio.return_value = 'Edit preset'
        st.selectbox.return_value = DEFAULT_ROW['id']
        st.text_input.side_effect = lambda label, **kw: kw['value']
        st.number_input.side_effect = lambda label, **kw: 5 if label == 'Bundles per square' else kw['value']
        st.form_submit_button.return_value = True
        render_management(st, PresetStore(client), client.rows)
        self.assertEqual(PresetStore(client).list_presets()[0]['bundles_per_square'], 5)
        self.assertEqual(prices(client.rows[0]), prices(DEFAULT_ROW))
        result, _ = run_app(preset_client=client, state=State())
        self.assertEqual(result['shingle_bundles'], 106)

    def test_selected_preset_uses_all_existing_price_columns(self):
        row = dict(DEFAULT_ROW, drip_edge_price=44.50, step_flashing_price=1.25,
                   ridge_hip_nails_price=3.0, delivery_price=200)
        result, _ = run_app(preset_client=FakeSupabase([row]))
        self.assertEqual(result['drip_edge_cost'], 17*44.50)
        self.assertEqual(result['step_flashing_cost'], 48*1.25)
        self.assertEqual(result['ridge_nail_cost'], 4*3.0)
        self.assertEqual(result['delivery_cost'], 200)

    def test_empty_or_invalid_presets_do_not_fall_back_or_write(self):
        for rows in [[], [dict(DEFAULT_ROW, shingles_price=None)], [dict(DEFAULT_ROW, bundles_per_square=0)]]:
            client = FakeSupabase(rows)
            with self.assertRaises(StopApp):
                run_app(preset_client=client)
            self.assertEqual(client.writes, [])


if __name__ == '__main__':
    unittest.main()
