"""Synthetic extracted-text fixtures exercise summary layouts without live PDFs."""
import unittest
from pathlib import Path
from eagleview import parse_eagleview, aggregate_structures, FIELDS
from test_estimator import run_app, REPORT, StopApp, State

META = 'Premium Report 12/28/2026 123 Main St Report: MULTI-1\n'
ONE = '''Total Area (All Pitches) = 2000 sq ft
Predominant Pitch = 6/12
Ridges = 40 ft Hips = 0 ft Valleys = 51 ft
Rakes = 60 ft Eaves/Starter = 100 ft
Drip Edge (Eaves + Rakes) = 160 ft
Step flashing = 20 ft Flashing = 10 ft
Total Penetrations = 3
'''
TWO = '''Total Area (All Pitches) = 500 sq ft
Predominant Pitch = 4/12
Ridges = 12 ft Hips = 8 ft Valleys = 0 ft
Rakes = 20 ft Eaves/Starter = 40 ft
Drip Edge (Eaves + Rakes) = 60 ft
Step flashing = 0 ft Flashing = 0 ft
Total Penetrations = 1
'''
COMBINED = '''Total Area (All Pitches) = 2500 sq ft
Predominant Pitch = 6/12
Ridges = 52 ft Hips = 8 ft Valleys = 51 ft
Rakes = 80 ft Eaves/Starter = 140 ft
Drip Edge (Eaves + Rakes) = 220 ft
Step flashing = 20 ft Flashing = 10 ft
Total Penetrations = 4
'''
MULTI = META + 'Report Summary\nAll Structures\n' + COMBINED + 'Structure #1\n' + ONE + 'Structure #2\n' + TWO

# Synthetic metadata and measurement-only layout; no customer identifiers.
EC_META = 'Extended Coverage 2D Report\nJanuary 1, 2026\nExample property\nReport Details Report:TEST-EC\n'
EC_SUMMARY = '''Report Summary
Below is a measurement summary of the values presented in this report.
Total Roof Facets = 10
Notes
Property observations appear before the measurement panel.
Lengths, Areas and Pitches
Ridges = 119 ft (5 Ridges)
Hips = 0 ft (0 Hips).
Valleys = 75 ft (7 Valleys)
Rakes* = 161 ft (13 Rakes)
Eaves/Starter** = 146 ft (12 Eaves)
Drip Edge (Eaves + Rakes) = 307 ft (25
Lengths)
Parapet Walls = 0 (0 Lengths).
Flashing = 6 ft (3 Lengths)
Step flashing = 33 ft (4 Lengths)
Total Area = 3,105 sq ft
Predominant Pitch = 5/12
Disclaimer: Field verification recommended.
'''


class StructureExtractionTests(unittest.TestCase):
    def test_extended_summary_measurements_and_missing_penetrations(self):
        report = parse_eagleview(EC_META + EC_SUMMARY)
        self.assertEqual(report['format'], 'Extended Coverage 2D')
        self.assertEqual(report['address'], 'Example property')
        self.assertEqual(report['report'], 'TEST-EC')
        self.assertEqual(report['structures'][1], dict(sqft=3105, ridge=119,
            hip=0, valley=75, rake=161, eave=146, drip=307, flashing=6,
            step=33, pitch='5/12', penetrations=None))
        self.assertEqual(report['warnings'], ['Structure #1: missing Penetrations.'])
        with self.assertRaises(StopApp):
            run_app(report_text=EC_META + EC_SUMMARY)
        result, _ = run_app({'Penetrations': 2.0,
            'I have reviewed the flagged measurements for the selected structures': True},
            report_text=EC_META + EC_SUMMARY)
        self.assertEqual(result['d']['squares'], 31.05)
        self.assertEqual(result['d']['penetrations'], 2)
        self.assertEqual(result['labor_total'], 31.05*325 + 307*2)

    def test_extended_cover_diagrams_and_waste_tables_do_not_supply_values(self):
        cover = EC_META + 'Total Area = 9999 sq ft\nPredominant Pitch = 9/12\n'
        waste = 'Areas per Pitch\nRoof Pitches 5/12\n3104.3\nWaste Calculation\nSquares * 31.33 32.66\n'
        report = parse_eagleview(cover + '\fLength Diagram\nHips = 999 ft\nTotal Penetrations = 99\f' + waste + EC_SUMMARY)
        self.assertEqual(report['structures'][1]['sqft'], 3105)
        self.assertEqual(report['structures'][1]['hip'], 0)
        self.assertIsNone(report['structures'][1]['penetrations'])

    def test_extended_numbered_structures_and_combined_totals(self):
        def page(identifier, measurements):
            return 'Report Summary\n' + identifier + '\nNotes\nProperty observations.\nLengths, Areas and Pitches\n' + measurements
        text = EC_META + page('Structure #1', ONE) + '\f' + page('Structure #2', TWO) + '\f' + page('All Structures', COMBINED)
        report = parse_eagleview(text)
        self.assertEqual(report['structures'], parse_eagleview(MULTI)['structures'])
        self.assertEqual(report['warnings'], [])
        for selected, expected in [([1], 20), ([2], 5), ([1, 2], 25)]:
            result, _ = run_app({f'Structure #{i}': i in selected for i in [1, 2]}, report_text=text)
            self.assertEqual(result['d']['squares'], expected)
        incomplete = parse_eagleview(text.replace('Hips = 0 ft', 'Hips = N/A', 1))
        self.assertIsNone(incomplete['structures'][1]['hip'])
        self.assertEqual(incomplete['combined']['hip'], 8)

    def test_extended_missing_values_and_trailing_notes_remain_missing(self):
        text = EC_META + EC_SUMMARY.replace('Hips = 0 ft (0 Hips).', 'Hips = N/A')
        text = text.replace('Disclaimer:', 'Notes\nHips = 999 ft\nDisclaimer:')
        report = parse_eagleview(text)
        self.assertIsNone(report['structures'][1]['hip'])
        self.assertIsNone(report['structures'][1]['penetrations'])

    def test_extended_table_and_repeated_summary_preserve_structure_scope(self):
        expected = parse_eagleview(MULTI)
        table = EC_META + 'Report Summary\nStructure #1 Structure #2 All Structures\n'
        for key, (label, _) in FIELDS.items():
            label = 'Total Area' if key == 'sqft' else 'Total Penetrations' if key == 'penetrations' else label
            values = [expected['structures'][1][key], expected['structures'][2][key], expected['combined'][key]]
            unit = ' sq ft' if key == 'sqft' else '' if key in ('pitch', 'penetrations') else ' ft'
            table += label + ' = ' + ' '.join(str(v) + unit for v in values) + '\n'
        parsed = parse_eagleview(table + '\f' + table)
        self.assertEqual(parsed['structures'], expected['structures'])
        self.assertEqual(parsed['warnings'], [])
        self.assertEqual(aggregate_structures(parsed, parsed['structures'])['sqft'], 2500)

    def test_premium_format_detection_and_notes_boundary_unchanged(self):
        report = parse_eagleview(META + 'Report Summary\n' + ONE + '\nNotes\nHips = 999 ft')
        self.assertEqual(report['format'], 'Premium')
        self.assertEqual(report['structures'][1]['hip'], 0)
        self.assertEqual(report['warnings'], [])

    def test_single_legacy_report(self):
        report = parse_eagleview(REPORT)
        self.assertEqual(list(report['structures']), [1])
        self.assertEqual(report['warnings'], [])
        self.assertEqual(report['structures'][1]['sqft'], 2000)
        result, st = run_app()
        st.checkbox.assert_any_call('Structure #1', value=True, key=f"structure_{result['report_key']}_1")

    def test_numbered_single_structure_and_zero_hips(self):
        report = parse_eagleview(META + 'Report Summary\nStructure #1\n' + ONE)
        self.assertEqual(report['structures'][1]['hip'], 0)
        self.assertEqual(report['structures'][1]['flashing'], 10)
        self.assertEqual(report['structures'][1]['step'], 20)
        self.assertEqual(report['warnings'], [])
        result, _ = run_app(report_text=META + 'Report Summary\nStructure #1\n' + ONE)
        self.assertEqual(result['d']['hip'], 0)

    def test_all_measurements_are_separate_and_aggregated_once(self):
        report = parse_eagleview(MULTI)
        self.assertEqual(report['warnings'], [])
        expected_one = dict(sqft=2000, ridge=40, hip=0, valley=51, eave=100, rake=60,
                            drip=160, flashing=10, step=20, pitch='6/12', penetrations=3)
        expected_two = dict(sqft=500, ridge=12, hip=8, valley=0, eave=40, rake=20,
                            drip=60, flashing=0, step=0, pitch='4/12', penetrations=1)
        self.assertEqual(report['structures'], {1: expected_one, 2: expected_two})
        data = aggregate_structures(report, report['structures'])
        self.assertEqual(data['sqft'], 2500)
        self.assertEqual(data['drip'], 220)
        self.assertEqual(data['hip'], 8)
        self.assertEqual(data['penetrations'], 4)
        self.assertEqual(data['pitch'], 'Structure #1: 6/12; Structure #2: 4/12')

    def test_checkbox_combinations_estimate_only_selected_structures(self):
        for selected, squares, drip, hip in [([1, 2], 25, 220, 8), ([1], 20, 160, 0), ([2], 5, 60, 8)]:
            with self.subTest(selected=selected):
                inputs = {f'Structure #{i}': i in selected for i in [1, 2]}
                result, _ = run_app(inputs, report_text=MULTI)
                self.assertEqual(result['selected_ids'], selected)
                self.assertEqual(result['d']['squares'], squares)
                self.assertEqual(result['d']['hip'], hip)
                self.assertEqual(result['labor_total'], squares*325 + drip*2)
                self.assertEqual(result['delivery_cost'], 150)
                self.assertEqual(result['grand_total'], result['labor_total']+result['material_total'])
                self.assertIn('<b>Selected structures:</b> ' + ', '.join(f'Structure #{i}' for i in selected), result['proposal_html'])
        with self.assertRaises(StopApp):
            run_app({'Structure #1': False, 'Structure #2': False}, report_text=MULTI)

    def test_all_selected_by_default(self):
        result, _ = run_app(report_text=MULTI)
        self.assertEqual(result['selected_ids'], [1, 2])
        self.assertEqual(result['d']['squares'], 25)

    def test_manual_edits_stay_per_structure(self):
        result, _ = run_app({'Structure #1 — Squares': 21.5,
                             'Structure #1 — Hip LF': 5.0,
                             'Structure #2 — Pitch': '8/12',
                             'Structure #2 — Penetrations': 2.0}, report_text=MULTI)
        self.assertEqual(result['d']['sqft'], 2650)
        self.assertEqual(result['d']['hip'], 13)
        self.assertEqual(result['d']['penetrations'], 5)
        self.assertIn('8/12', result['d']['pitch'])

    def test_small_rounding_difference_uses_sum_not_combined(self):
        text = MULTI.replace('= 2500 sq ft', '= 2501 sq ft').replace('Ridges = 52 ft', 'Ridges = 53 ft')
        report = parse_eagleview(text)
        self.assertEqual(report['warnings'], [])
        self.assertEqual(len(report['rounding_notes']), 2)
        result, _ = run_app(report_text=text)
        self.assertEqual(result['d']['sqft'], 2500)
        self.assertEqual(result['d']['ridge'], 52)

    def test_large_discrepancy_flagged_and_confirmation_required(self):
        text = MULTI.replace('= 2500 sq ft', '= 3000 sq ft')
        report = parse_eagleview(text)
        self.assertTrue(any('structure sum 2500' in w for w in report['warnings']))
        with self.assertRaises(StopApp):
            run_app(report_text=text)
        result, _ = run_app({'I have reviewed the flagged measurements for the selected structures': True}, report_text=text)
        self.assertEqual(result['d']['sqft'], 2500)

    def test_missing_hips_not_zero_or_combined_fallback(self):
        text = MULTI.replace('Hips = 0 ft', 'Hips = N/A')
        report = parse_eagleview(text)
        self.assertIsNone(report['structures'][1]['hip'])
        self.assertEqual(report['combined']['hip'], 8)
        self.assertTrue(any('Structure #1: missing Hips' in w for w in report['warnings']))
        with self.assertRaises(StopApp):
            run_app({'I have reviewed the flagged measurements for the selected structures': True}, report_text=text)
        result, _ = run_app({'Structure #1 — Hip LF': 0.0,
                             'I have reviewed the flagged measurements for the selected structures': True}, report_text=text)
        self.assertEqual(result['d']['hip'], 8)

    def test_step_flashing_is_not_regular_flashing(self):
        text = META + 'Report Summary\nStructure #1\n' + ONE.replace(' Flashing = 10 ft', '')
        report = parse_eagleview(text)
        self.assertIsNone(report['structures'][1]['flashing'])
        self.assertEqual(report['structures'][1]['step'], 20)

    def test_summary_pages_exclude_other_diagrams(self):
        text = META + 'Area Diagram\n' + COMBINED.replace('2500', '9999') + '\f' + MULTI + '\fLength Diagram\nHips = 999 ft'
        report = parse_eagleview(text)
        self.assertEqual(report['structures'][1]['hip'], 0)
        self.assertEqual(report['combined']['sqft'], 2500)

    def test_repeated_summary_not_double_counted(self):
        report = parse_eagleview(MULTI + '\f' + MULTI)
        self.assertEqual(report['warnings'], [])
        self.assertEqual(aggregate_structures(report, report['structures'])['sqft'], 2500)

    def test_conflicting_repeated_structure_requires_manual_value(self):
        report = parse_eagleview(MULTI + '\f' + MULTI.replace('Hips = 0 ft', 'Hips = 20 ft'))
        self.assertIsNone(report['structures'][1]['hip'])
        self.assertTrue(any('conflicting Hips' in w for w in report['warnings']))

    def test_structure_table(self):
        text = META + '''Report Summary
Structure #1    Structure #2    All Structures
Total Area (All Pitches) = 2000 sq ft 500 sq ft 2500 sq ft
Predominant Pitch = 6/12 4/12 6/12
Ridges = 40 ft 12 ft 52 ft
Hips = 0 ft 8 ft 8 ft
Valleys = 51 ft 0 ft 51 ft
Eaves/Starter = 100 ft 40 ft 140 ft
Rakes = 60 ft 20 ft 80 ft
Drip Edge (Eaves + Rakes) = 160 ft 60 ft 220 ft
Flashing = 10 ft 0 ft 10 ft
Step flashing = 20 ft 0 ft 20 ft
Total Penetrations = 3 1 4
'''
        report = parse_eagleview(text)
        self.assertEqual(report['structures'], parse_eagleview(MULTI)['structures'])
        self.assertEqual(report['warnings'], [])
        bad = parse_eagleview(text.replace('Hips = 0 ft 8 ft 8 ft', 'Hips = 8 ft 8 ft'))
        self.assertIsNone(bad['structures'][1]['hip'])
        self.assertIsNone(bad['structures'][2]['hip'])
        self.assertTrue(any('Ambiguous Hips table row' in w for w in bad['warnings']))

    def test_combined_after_structures_does_not_leak(self):
        text = META + 'Report Summary\nStructure #1\n' + ONE + 'Structure #2\n' + TWO + 'Combined Totals\n' + COMBINED
        self.assertEqual(parse_eagleview(text)['structures'], parse_eagleview(MULTI)['structures'])

    def test_penetrations_must_match_exactly(self):
        report = parse_eagleview(MULTI.replace('Total Penetrations = 4', 'Total Penetrations = 5'))
        self.assertTrue(any('Penetrations: structure sum 4' in w for w in report['warnings']))

    def test_upload_and_structure_widget_keys_are_isolated(self):
        _, first = run_app(report_text=MULTI)
        _, second = run_app(report_text=MULTI.replace('MULTI-1', 'MULTI-2'))
        keys_one = {c.kwargs['key'] for c in first.number_input.call_args_list if c.kwargs.get('key', '').startswith('m_')}
        keys_two = {c.kwargs['key'] for c in second.number_input.call_args_list if c.kwargs.get('key', '').startswith('m_')}
        self.assertTrue(keys_one.isdisjoint(keys_two))
        self.assertEqual(len(keys_one), 20)

    def test_third_structure_and_nonconsecutive_ids(self):
        text = MULTI.replace('All Structures\n' + COMBINED, '') + 'Structure #4\n' + TWO
        result, _ = run_app({'Structure #1': False, 'Structure #2': False}, report_text=text)
        self.assertEqual(result['selected_ids'], [4])
        self.assertEqual(result['d']['squares'], 5)

    def test_edits_survive_deselection(self):
        state = State()
        run_app({'Structure #1 — Squares': 22.0}, report_text=MULTI, state=state)
        result, _ = run_app({'Structure #1': False}, report_text=MULTI, state=state)
        self.assertEqual(result['d']['squares'], 5)
        result, _ = run_app(report_text=MULTI, state=state)
        self.assertEqual(result['d']['squares'], 27)

    def test_wrapped_labels_and_footnotes(self):
        text = META + 'Report Summary\nStructure #1\n' + ONE.replace('Total Penetrations', 'Total\nPenetrations').replace('Rakes =', 'Rakes† =').replace('Eaves/Starter =', 'Eaves/Starter‡ =')
        report = parse_eagleview(text)
        self.assertEqual(report['warnings'], [])
        self.assertEqual(report['structures'][1]['penetrations'], 3)

    def test_empty_report_cannot_produce_zero_estimate(self):
        report = parse_eagleview('')
        self.assertTrue(report['warnings'])
        self.assertTrue(all(value is None for value in report['structures'][1].values()))
        with self.assertRaises(StopApp):
            run_app(report_text='')

    def test_invalid_pitch_and_noninteger_penetrations_stop_estimate(self):
        for label, value in [('Pitch', '6/0'), ('Penetrations', 1.5)]:
            with self.subTest(label=label), self.assertRaises(StopApp):
                run_app({label: value})

    def test_actual_eagleview_summary_layout(self):
        # Measurement-only excerpts from the supplied PDF; no address/contact data.
        text = (Path(__file__).parent / 'tests/fixtures/eagleview_two_structures.txt').read_text(encoding='utf-8')
        report = parse_eagleview(text)
        self.assertEqual(report['warnings'], [])
        self.assertEqual(report['structures'][1], dict(sqft=3816, ridge=107, hip=0,
            valley=59, eave=139, rake=156, drip=295, flashing=3, step=29, pitch='6/12', penetrations=6))
        self.assertEqual(report['structures'][2], dict(sqft=1210, ridge=32, hip=0,
            valley=0, eave=65, rake=75, drip=140, flashing=0, step=0, pitch='8/12', penetrations=0))
        self.assertEqual(report['combined']['hip'], 0)
        self.assertEqual(report['combined']['sqft'], 5027)
        self.assertEqual(len(report['rounding_notes']), 4)
        for selected, area, drip in [([1], 3816, 295), ([2], 1210, 140), ([1, 2], 5026, 435)]:
            with self.subTest(selected=selected):
                result, _ = run_app({f'Structure #{i}': i in selected for i in [1, 2]}, report_text=text)
                self.assertAlmostEqual(result['d']['sqft'], area)
                self.assertEqual(result['d']['drip'], drip)
                self.assertEqual(result['d']['hip'], 0)
                self.assertAlmostEqual(result['labor_total'], area/100*325 + drip*2)


if __name__ == '__main__':
    unittest.main()
