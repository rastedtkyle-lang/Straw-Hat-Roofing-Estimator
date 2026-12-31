"""Run with python -m unittest test_estimator (no live credentials needed)."""
import io
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import runpy
import subprocess
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
from preset_test_support import FakeSupabase

APP = Path(__file__).resolve().parent / 'app.py'
REPORT = '''Premium Report 9/30/2026 123 Main St Report: TEST-1
Total Area (All Pitches) = 2000 sq ft
Predominant Pitch = 6/12
Ridges = 40 ft Hips = 20 ft Valleys = 51 ft
Rakes = 60 ft Eaves/Starter = 100 ft
Drip Edge (Eaves + Rakes) = 160 ft
Flashing = 10 ft Step flashing = 20 ft Total Penetrations = 3'''


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class StopApp(Exception):
    pass


def run_app(inputs=None, source=None, report_text=REPORT, state=None, preset_client=None, secrets=None):
    inputs = inputs or {}
    st = MagicMock()
    st.session_state = state if state is not None else State()
    st.secrets = {'SUPABASE_URL': 'https://example.supabase.co',
                  'SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_test_placeholder'} if secrets is None else secrets
    st.sidebar.radio.side_effect = lambda label, options: inputs.get(label, options[0])
    st.button.return_value = False
    st.form_submit_button.return_value = False
    st.checkbox.side_effect = lambda label, **kw: inputs.get(label, kw["value"])
    st.stop.side_effect = StopApp
    st.number_input.side_effect = lambda label, **kw: inputs.get(label, kw['value'])
    st.selectbox.side_effect = lambda label, options, **kw: inputs.get(label, list(options)[0])
    st.text_input.side_effect = lambda label, **kw: inputs.get(label, kw.get('value', ''))
    st.text_area.side_effect = lambda label, value, **kw: value
    st.file_uploader.return_value = io.BytesIO(report_text.encode('utf-8'))
    def columns(count):
        result = [MagicMock() for _ in range(count)]
        for column in result:
            column.number_input.side_effect = st.number_input.side_effect
        return result
    st.columns.side_effect = columns
    pdf = ModuleType('pypdf')
    pdf.PdfReader = lambda _: SimpleNamespace(pages=[SimpleNamespace(extract_text=lambda: report_text)])
    sb = ModuleType('supabase')
    sb.create_client = lambda *args: preset_client if preset_client is not None else FakeSupabase()
    with patch.dict(sys.modules, {'streamlit': st, 'pypdf': pdf, 'supabase': sb}):
        if source is None:
            result = runpy.run_path(str(APP))
        else:
            result = {}
            exec(compile(source, 'remote_app.py', 'exec'), result)
    return result, st


class EstimatorTests(unittest.TestCase):
    def test_waste_ui_minimum_and_existing_default(self):
        result, st = run_app()
        call = next(c for c in st.number_input.call_args_list if c.args[0] == 'Shingle waste %')
        self.assertEqual(call.kwargs['min_value'], 0.0)
        self.assertEqual(call.kwargs['value'], 6.0)
        self.assertEqual(result['waste'], 6.0)
        self.assertEqual(result['shingle_bundles'], 64)

    def test_waste_zero_and_positive_boundaries(self):
        for waste, bundles in [(0.0, 60), (-0.0, 60), (0.001, 61), (6.0, 64), (8.0, 65), (100.0, 120)]:
            with self.subTest(waste=waste):
                result, _ = run_app({'Shingle waste %': waste})
                self.assertEqual(result['shingle_bundles'], bundles)
                self.assertEqual(result['shingle_cost'], bundles * 39.50)

    def test_invalid_waste_cannot_reach_calculations_or_export(self):
        # The test double bypasses widget limits to exercise the arithmetic guard.
        for waste in [-0.001, -1.0, -100.0, -150.0, float('nan'), float('inf'), -float('inf'), None]:
            with self.subTest(waste=waste):
                source = APP.read_text(encoding='utf-8')
                # Capture globals on stop to prove no quantities/totals were produced.
                with patch('builtins.exec', wraps=exec) as execute:
                    with self.assertRaises(StopApp):
                        run_app({'Shingle waste %': waste}, source=source)
                namespace = next(c.args[1] for c in execute.call_args_list
                                 if getattr(c.args[0], 'co_filename', None) == 'remote_app.py')
                namespace['st'].error.assert_called_with('Shingle waste must be a finite percentage of zero or greater.')
                namespace['st'].download_button.assert_not_called()
                for name in ['order_squares', 'shingle_bundles', 'shingle_cost', 'grand_total']:
                    self.assertNotIn(name, namespace)

    def test_eight_percent_hip_waste_preserves_other_quantities(self):
        baseline, _ = run_app()
        result, _ = run_app({'Shingle waste %': 8.0})
        self.assertGreater(result['d']['hip'], 0)
        self.assertEqual(result['shingle_bundles'], 65)
        for name in ['starter_bundles', 'ridge_cap_bundles', 'underlayment_rolls',
                     'ice_water_rolls', 'shingle_nail_boxes', 'ridge_nail_rolls',
                     'henry_tubes', 'valley_quantity', 'labor_total']:
            self.assertEqual(result[name], baseline[name])

    def test_default_subtotal_tax_and_export(self):
        result, st = run_app()
        subtotal = (64*39.50 + 79.50 + 2*87.50 + 2*77.50 + 5*77.50
                    + 17*12 + 48*.58 + 2*35 + 4*2.50 + 2*12 + 149 + 150)
        self.assertAlmostEqual(result['material_subtotal'], subtotal)
        self.assertEqual(result['material_sales_tax'], 311.84)
        self.assertEqual(result['material_total'], 4271.68)
        self.assertEqual(result['material_cost_total'], 4271.68)
        self.assertEqual(result['grand_total'], result['labor_total'] + 4271.68)
        st.write.assert_any_call('Material Subtotal: $3,959.84')
        st.write.assert_any_call('Material Sales Tax (7.875%): $311.84')
        for text in ['Material Subtotal: $3,959.84', 'Material Sales Tax (7.875%): $311.84',
                     'Total Material Cost (including tax): $4,271.68']:
            self.assertIn(text, result['proposal_html'])

    def test_hidden_valley_boundaries(self):
        for feet, count in [(0, 0), (1, 1), (50, 1), (50.01, 2), (51, 2), (100, 2), (101, 3)]:
            with self.subTest(feet=feet):
                result, st = run_app({'Valley LF': feet})
                self.assertEqual(result['valley_quantity'], count)
                self.assertEqual(result['valley_cost'], count*74.50)
                st.write.assert_any_call(f'Hidden Valley: {feet:.0f} LF - ${count*74.50:,.2f}')

    def test_w_valley_overlap_boundaries(self):
        for feet, count in [(0, 0), (1, 1), (10, 1), (10.01, 2), (19.5, 2),
                            (19.51, 3), (29, 3), (29.01, 4), (50, 6)]:
            with self.subTest(feet=feet):
                result, _ = run_app({'Valley LF': feet, 'Valley material': 'W-Valley',
                                     'Hidden Valley flashing / 50 LF roll': 999})
                self.assertEqual(result['valley_quantity'], count)
                self.assertEqual(result['valley_cost'], count*44.50)

    def test_every_editable_price_and_no_duplicate_inputs(self):
        baseline, st = run_app({'Cap staples quantity': 2, 'Regular staples quantity': 3,
                                 'Material sales tax (%)': 0.0})
        cases = [
            ('Shingles / bundle', 39.50, 64, 'shingle_cost'),
            ('Hip & Ridge / bundle', 87.50, 2, 'ridge_cap_cost'),
            ('Starter / 100-LF bundle', 79.50, 1, 'starter_cost'),
            ('Eave Guard / Ice & Water / 65-LF roll', 77.50, 5, 'ice_water_cost'),
            ('Synthetic underlayment / 10-square roll', 77.50, 2, 'underlayment_cost'),
            ('Hidden Valley flashing / 50 LF roll', 74.50, 2, 'valley_cost'),
            ('1-1/4" shingle nails / box', 35, 2, 'shingle_nail_cost'),
            ('Cap staples / unit', 50, 2, 'cap_staples_cost'),
            ('Regular staples / unit', 12, 3, 'staples_cost'),
            ('Henry Wet Patch / tube', 12, 2, 'henry_cost'),
            ('Delivery / job', 150, 1, 'delivery_cost'),
        ]
        for label, default, count, variable in cases:
            with self.subTest(label=label):
                calls = [call for call in st.number_input.call_args_list if call.args[0] == label]
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0].kwargs['value'], default)
                result, _ = run_app({label: default+10, 'Cap staples quantity': 2,
                                     'Regular staples quantity': 3, 'Material sales tax (%)': 0.0})
                self.assertEqual(result[variable], count*(default+10))
                self.assertAlmostEqual(result['material_total']-baseline['material_total'], count*10)
                self.assertAlmostEqual(result['grand_total']-baseline['grand_total'], count*10)
        result, _ = run_app({'Valley material': 'W-Valley', 'W-Valley / 10-ft piece': 60})
        self.assertEqual(result['valley_cost'], 360)
        self.assertEqual(baseline['cap_staples_cost'], 100)
        self.assertEqual(baseline['staples_cost'], 36)

    def test_coverage_and_existing_quantity_rules(self):
        for feet, rolls in [(0, 0), (32.5, 1), (32.51, 2), (65, 2), (65.01, 3)]:
            result, _ = run_app({'Eave/Starter LF': feet, 'Valley LF': 0})
            self.assertEqual(result['ice_water_rolls'], rolls)
        result, _ = run_app({'Eave/Starter LF': 0, 'Valley LF': 32.5})
        self.assertEqual(result['ice_water_rolls'], 1)
        for squares, nails, henry, synthetic in [(0, 0, 0, 0), (10, 1, 1, 1),
                                                (15, 1, 2, 2), (15.01, 2, 2, 2), (30, 2, 3, 3)]:
            result, _ = run_app({'Squares': squares, 'Eave/Starter LF': 0})
            self.assertEqual(result['shingle_nail_boxes'], nails)
            self.assertEqual(result['henry_tubes'], henry)
            self.assertEqual(result['underlayment_rolls'], synthetic)

    def test_tax_overrides_and_zero_prices(self):
        for valley in ['Hidden Valley', 'W-Valley']:
            for rate in [0.0, 5.0, 7.875]:
                result, _ = run_app({'Valley material': valley, 'Material sales tax (%)': rate})
                expected_tax = round(result['material_subtotal']*rate/100, 2)
                self.assertEqual(result['material_sales_tax'], expected_tax)
                self.assertEqual(result['material_cost_total'], round(result['material_subtotal']+expected_tax, 2))
                self.assertEqual(result['grand_total'], result['labor_total']+result['material_cost_total'])
        baseline, _ = run_app()
        inputs = {label: 0.0 for _, label, _ in baseline['MATERIAL_PRICES']}
        inputs.update({label: 0.0 for _, label in baseline['fields']})
        result, _ = run_app(inputs)
        self.assertEqual(result['material_subtotal'], 0)
        self.assertEqual(result['material_sales_tax'], 0)
        self.assertEqual(result['material_total'], 0)

    def test_materials_and_unrelated_features_preserved(self):
        source = subprocess.check_output(['git', 'show', 'e8c5eab:app.py'], cwd=APP.parent).decode('utf-8')
        previous, _ = run_app(source=source)
        current, _ = run_app()
        for key in ['labor_total', 'lines', 'delivery_cost',
                    'valley_cost', 'd', 'scope', 'shingle_bundles', 'starter_bundles',
                    'ridge_cap_bundles', 'drip_edge_cost', 'step_flashing_cost',
                    'ridge_nail_cost', 'henry_tubes', 'shingle_nail_boxes']:
            self.assertEqual(current[key], previous[key], key)

    def test_default_labor_and_export(self):
        result, st = run_app()
        self.assertEqual(result['lines'], [('Roofing labor', '20.00 squares', 6500),
                                           ('Drip edge labor', '160 LF', 320)])
        self.assertEqual(result['labor_total'], 6820)
        self.assertEqual(result['grand_total'], 11091.68)
        self.assertIn('Labor: $6,820.00', result['proposal_html'])
        self.assertIn('Grand Total: $11,091.68', result['proposal_html'])
        self.assertIn('<td>Roofing labor</td>', result['proposal_html'])
        self.assertIn('<td>Drip edge labor</td>', result['proposal_html'])
        for label in ['Ridge cap', 'Hip cap', 'Valley', 'Flashing', 'Step flashing']:
            self.assertNotIn(f'<td>{label}</td>', result['proposal_html'])
        st.expander.assert_any_call('Labor Pricing', expanded=False)
        self.assertNotIn('temporary prototype', str(st.caption.call_args_list))
        rows = st.dataframe.call_args.args[0]
        self.assertEqual([row['Item'] for row in rows], ['Roofing labor', 'Drip edge labor'])

    def test_editable_labor_rates_actual_squares_and_other(self):
        result, _ = run_app({'Roofing labor / square': 400.0, 'Drip edge labor / LF': 3.0,
                             'Other / job': 125.0, 'Squares': 20.5, 'Drip Edge LF': 160.5,
                             'Shingle waste %': 25.0})
        expected = 20.5*400 + 160.5*3 + 125
        self.assertEqual(result['labor_total'], expected)
        self.assertEqual(result['lines'][-1], ('Other', '1 job', 125.0))
        self.assertEqual(result['grand_total'], expected + result['material_total'])
        self.assertIn(f'Labor: ${expected:,.2f}', result['proposal_html'])
        self.assertEqual(result['order_squares'], 20.5*1.25)

    def test_waste_and_included_work_do_not_add_labor(self):
        baseline, _ = run_app()
        result, _ = run_app({'Shingle waste %': 25.0, 'Ridge LF': 200, 'Hip LF': 200,
                             'Valley LF': 200, 'Flashing LF': 200, 'Step Flashing LF': 200})
        self.assertEqual(result['labor_total'], baseline['labor_total'])
        self.assertEqual(result['lines'], baseline['lines'])
        self.assertGreater(result['shingle_bundles'], baseline['shingle_bundles'])

    def test_zero_labor_rates(self):
        result, _ = run_app({'Roofing labor / square': 0.0, 'Drip edge labor / LF': 0.0})
        self.assertEqual(result['lines'], [])
        self.assertEqual(result['labor_total'], 0)
        self.assertEqual(result['grand_total'], result['material_total'])

    def test_only_three_labor_inputs(self):
        source = APP.read_text(encoding='utf-8')
        section = source[source.index('with st.expander("Labor Pricing"'):source.index('MATERIAL_PRICES =')]
        self.assertEqual(section.count('number_input('), 3)
        for label in ['Roofing labor / square', 'Drip edge labor / LF', 'Other / job']:
            self.assertIn(label, section)
        for label in ['Ridge cap / LF', 'Hip cap / LF', 'Valley / LF', 'Flashing / LF', 'Step flashing / LF']:
            self.assertNotIn(label, section)

    def test_eagleview_ice_water_and_felt_costs_and_totals(self):
        report_text = (APP.parent / 'tests/fixtures/eagleview_two_structures.txt').read_text(encoding='utf-8')
        old_source = subprocess.check_output(['git', 'show', 'e8c5eab:app.py'], cwd=APP.parent).decode('utf-8')
        for selected, ice, felt in [([1], 7, 3), ([2], 2, 1), ([1, 2], 9, 4)]:
            with self.subTest(selected=selected):
                inputs = {f'Structure #{i}': i in selected for i in [1, 2]}
                result, st = run_app(inputs, report_text=report_text)
                previous, _ = run_app(inputs, source=old_source, report_text=report_text)
                self.assertEqual(result['ice_water_rolls'], ice)
                self.assertEqual(result['underlayment_rolls'], felt)
                self.assertEqual(result['ice_water_cost'], ice * 77.50)
                self.assertEqual(result['underlayment_cost'], felt * 77.50)
                expected_subtotal = round(previous['material_subtotal'] - previous['ice_water_cost']
                                          - previous['underlayment_cost'] + (ice + felt)*77.50, 2)
                expected_tax = float((Decimal(str(expected_subtotal))*Decimal('0.07875')).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
                expected_total = round(expected_subtotal + expected_tax, 2)
                self.assertEqual(result['material_subtotal'], expected_subtotal)
                self.assertEqual(result['material_sales_tax'], expected_tax)
                self.assertEqual(result['material_total'], expected_total)
                self.assertEqual(result['material_cost_total'], expected_total)
                self.assertEqual(result['grand_total'], previous['labor_total'] + expected_total)
                st.write.assert_any_call(f'Ice & Water: {ice} rolls — ${ice*77.50:,.2f}')
                st.write.assert_any_call(f'Underlayment: {felt} rolls — ${felt*77.50:,.2f}')
                self.assertIn(f'Total Material Cost (including tax): ${expected_total:,.2f}', result['proposal_html'])
                self.assertIn(f"Grand Total: ${result['grand_total']:,.2f}", result['proposal_html'])

    def test_felt_area_clamp_boundaries_and_no_valley_or_waste_deduction(self):
        for squares, eave, expected_area, rolls in [(0, 10, 0, 0), (6, 100, 0, 0),
                                                   (5, 100, 0, 0), (16, 100, 1000, 1),
                                                   (16.01, 100, 1001, 2)]:
            with self.subTest(squares=squares):
                for valley, waste in [(0, 0), (200, 50)]:
                    result, _ = run_app({'Squares': squares, 'Eave/Starter LF': eave,
                                         'Valley LF': valley, 'Shingle waste %': waste})
                    self.assertAlmostEqual(result['felt_area'], expected_area)
                    self.assertEqual(result['underlayment_rolls'], rolls)

    def test_material_requirements_combined_before_roll_rounding(self):
        report_text = (APP.parent / 'tests/fixtures/eagleview_two_structures.txt').read_text(encoding='utf-8')
        inputs = {}
        for i in [1, 2]:
            inputs.update({f'Structure #{i} — Squares': 1.0,
                           f'Structure #{i} — Eave/Starter LF': 1.0,
                           f'Structure #{i} — Valley LF': 0.0})
        result, _ = run_app(inputs, report_text=report_text)
        self.assertEqual(result['felt_area'], 188)
        self.assertEqual(result['underlayment_rolls'], 1)
        self.assertEqual(result['ice_water_rolls'], 1)
        for i in [1, 2]:
            alone, _ = run_app(dict(inputs, **{f'Structure #{3-i}': False}), report_text=report_text)
            self.assertEqual(alone['underlayment_rolls'], 1)
            self.assertEqual(alone['ice_water_rolls'], 1)

    def test_ice_water_two_eave_rows_and_two_valley_layers(self):
        for eave, valley, rolls in [(0, 0, 0), (32.5, 0, 1), (0, 32.5, 1),
                                    (16.25, 16.25, 1), (16.25, 16.26, 2), (65, 65, 4)]:
            with self.subTest(eave=eave, valley=valley):
                result, _ = run_app({'Eave/Starter LF': eave, 'Valley LF': valley})
                self.assertEqual(result['ice_water_rolls'], rolls)


if __name__ == '__main__':
    unittest.main()
