"""Synthetic, privacy-safe cases for layout-independent measurement parsing."""
import unittest
from eagleview import parse_eagleview, aggregate_structures
from test_eagleview import META, ONE, TWO, COMBINED, MULTI, EC_META, EC_SUMMARY
from test_estimator import run_app, StopApp


class LayoutTests(unittest.TestCase):
    def test_all_structures_only_is_explicitly_whole_report(self):
        report = parse_eagleview(META + 'Report Summary\nAll Structures\n' + ONE)
        self.assertEqual(report['scope'], 'whole_report')
        self.assertEqual(report['structures'][1]['sqft'], 2000)
        self.assertEqual(aggregate_structures(report, report['structures'])['sqft'], 2000)
        self.assertTrue(any('entire report' in w for w in report['warnings']))
        with self.assertRaises(StopApp):
            run_app(report_text=META + 'Report Summary\nAll Structures\n' + ONE)

    def test_continuation_panel_found_on_any_page(self):
        for before in [0, 3, 12]:
            text = ('Image page\f' * before + META + 'Report Summary\nAll Structures\n'
                    + 'Waste Calculation\nSquares * 44.66\fAll Structures Totals\n'
                    + 'Lengths, Areas and Pitches\n' + ONE)
            report = parse_eagleview(text)
            self.assertEqual(report['structures'][1]['sqft'], 2000)
            self.assertEqual(report['source_pages'], [before+1, before+2])

    def test_four_additional_measurement_only_sample_regressions(self):
        # Values checked against local reports; no dates, identifiers, or properties.
        cases = [(2210,24,122,14,0,194,194,0,0,'5/12',None),
                 (6727,143,0,39,179,182,361,2,84,'5/12',5),
                 (2696,110,0,93,163,100,263,2,24,'6/12',None),
                 (1672,51,0,0,68,97,165,0,0,'3/12',None)]
        for area,ridge,hip,valley,rake,eave,drip,flashing,step,pitch,penetrations in cases:
            text = (META + 'Report Summary\nAll Structures\nAll Structures Totals\n'
                    f'Lengths, Areas and Pitches\nRidges = {ridge} ft\nHips = {hip} ft\n'
                    f'Valleys = {valley} ft\nRakes = {rake} ft\nEaves/Starter = {eave} ft\n'
                    f'Drip Edge = {drip} ft\nFlashing = {flashing} ft\nStep flashing = {step} ft\n'
                    f'Predominant Pitch = {pitch}\nTotal Area = {area} sq ft\n')
            if penetrations is not None:
                text += f'Total Penetrations = {penetrations}\n'
            row = parse_eagleview(text)['structures'][1]
            self.assertEqual(row, dict(sqft=area,ridge=ridge,hip=hip,valley=valley,rake=rake,
                eave=eave,drip=drip,flashing=flashing,step=step,pitch=pitch,penetrations=penetrations))

    def test_label_and_unit_variations(self):
        variants = ONE.replace('Total Area (All Pitches) = 2000 sq ft', 'Roof Area: 2\u202f000 ft²')
        variants = variants.replace('Ridges = 40 ft', 'Ridge Length: 40 feet').replace('Hips = 0 ft', 'Total Hip: 0 LF')
        variants = variants.replace('Total Penetrations = 3', 'Number of Penetrations: 3')
        variants = variants.replace('Rakes = 60 ft', "Total Rake: 60′")
        report = parse_eagleview(META + 'Roof Measurements:\n' + variants)
        self.assertEqual(report['structures'], parse_eagleview(META + ONE)['structures'])

    def test_units_in_row_headers_and_no_assignment_character(self):
        text = META + 'Measurement Summary:\nRoof Area (sq ft) 2000\nRidge (ft) 40\nHips 0 ft\nPitch 6/12\n'
        row = parse_eagleview(text)['structures'][1]
        self.assertEqual((row['sqft'],row['ridge'],row['hip'],row['pitch']), (2000,40,0,'6/12'))

    def test_row_oriented_pipe_table(self):
        text = META + '''Report Summary
Structure | Area (sq ft) | Ridges (ft) | Hips (ft) | Pitch | Total Penetrations
1 | 2000 | 40 | 0 | 6/12 | 3
2 | 500 | 12 | 8 | 4/12 | 1
All Structures | 2500 | 52 | 8 | 6/12 | 4
'''
        report = parse_eagleview(text)
        self.assertEqual(set(report['structures']), {1,2})
        self.assertEqual(report['structures'][1]['sqft'], 2000)
        self.assertEqual(report['structures'][2]['hip'], 8)
        self.assertEqual(report['combined']['penetrations'], 4)
        self.assertIsNone(report['structures'][1]['valley'])

    def test_row_oriented_tab_table_and_empty_cell(self):
        text = META + 'Report Summary\nBuilding\tArea (sq ft)\tHips (ft)\tPitch\n1\t2000\t\t6/12\n2\t500\t8\t4/12\n'
        report = parse_eagleview(text)
        self.assertIsNone(report['structures'][1]['hip'])
        self.assertEqual(report['structures'][2]['hip'], 8)
        self.assertEqual(report['structures'][1]['pitch'], '6/12')

    def test_bad_table_width_is_not_shifted_or_filled(self):
        text = META + 'Report Summary\nStructure | Area (sq ft) | Hips (ft)\n1 | 2000\n2 | 500 | 8\n'
        report = parse_eagleview(text)
        self.assertIsNone(report['structures'][1]['sqft'])
        self.assertEqual(report['structures'][2]['hip'], 8)

    def test_column_table_header_units(self):
        text = META + 'Report Summary\nStructure #1 Structure #2 All Structures\nRoof Area (sq ft) | 2000 | 500 | 2500\nHips (ft) | 0 | 8 | 8\n'
        report = parse_eagleview(text)
        self.assertEqual(report['structures'][1]['sqft'], 2000)
        self.assertEqual(report['structures'][2]['hip'], 8)

    def test_combined_ridge_hip_label_not_split_into_hips(self):
        report = parse_eagleview(META + 'Report Summary\nTotal Ridges / Hips = 140 ft\nTotal Area = 2000 sq ft\n')
        self.assertIsNone(report['structures'][1]['ridge'])
        self.assertIsNone(report['structures'][1]['hip'])

    def test_unrelated_numbers_do_not_become_measurements(self):
        text = META + 'Report Summary\nHips = N/A\nParapet Walls = 20 ft\nTotal Penetrations = 5\nTotal Roof Facets = 14\n'
        row = parse_eagleview(text)['structures'][1]
        self.assertIsNone(row['hip'])
        self.assertEqual(row['penetrations'], 5)

    def test_negative_and_invalid_values_remain_missing(self):
        for value in ['-5 ft','−5 ft','N/A','?','NaN','Infinity','']:
            with self.subTest(value=value):
                row = parse_eagleview(META + 'Report Summary\nHips = '+value+'\n')['structures'][1]
                self.assertIsNone(row['hip'])
        for field,value,key in [('Pitch','6/0','pitch'),('Total Penetrations','1.5','penetrations')]:
            self.assertIsNone(parse_eagleview(META+'Report Summary\n'+field+' = '+value)['structures'][1][key])

    def test_building_aliases_do_not_mix_scopes(self):
        text = MULTI.replace('Structure #1','Building No. 1').replace('Structure #2','Building #2')
        self.assertEqual(parse_eagleview(text)['structures'], parse_eagleview(MULTI)['structures'])

    def test_notes_before_panel_supported_for_both_families(self):
        for prefix in [META, EC_META]:
            row = parse_eagleview(prefix + EC_SUMMARY)['structures'][1]
            self.assertEqual(row['sqft'], 3105)

    def test_inconsistent_perimeter_requires_review(self):
        report = parse_eagleview(META+'Report Summary\n'+ONE.replace('= 160 ft','= 999 ft'))
        self.assertTrue(any('drip edge differs' in w for w in report['warnings']))

    def test_empty_scanned_text_requests_manual_entry(self):
        report = parse_eagleview('\f\f')
        self.assertTrue(any('OCR is not enabled' in w for w in report['warnings']))
        self.assertTrue(all(v is None for v in report['structures'][1].values()))

    def test_numbered_measurements_never_filled_from_whole_report(self):
        text = MULTI.replace('Hips = 0 ft','Hips = N/A')
        report = parse_eagleview(text)
        self.assertIsNone(report['structures'][1]['hip'])
        self.assertEqual(report['combined']['hip'], 8)

    def test_page_order_does_not_change_numbered_structures(self):
        pages = [META+'Report Summary\nStructure #1\n'+ONE,
                 'Report Summary\nStructure #2\n'+TWO,
                 'Report Summary\nAll Structures\n'+COMBINED]
        self.assertEqual(parse_eagleview('\f'.join(pages))['structures'],parse_eagleview('\f'.join(reversed(pages)))['structures'])

    def test_wrapped_hyphenated_step_and_eave_alias(self):
        text = META+'Roof Summary\n'+ONE.replace('Step flashing', 'Step-\nflashing').replace('Eaves/Starter','Eaves & Starter')
        self.assertEqual(parse_eagleview(text)['structures'],parse_eagleview(META+ONE)['structures'])

    def test_numeric_overflow_cannot_reach_estimate(self):
        report = parse_eagleview(META+'Report Summary\nTotal Area = '+('9'*400)+' sq ft\n')
        self.assertIsNone(report['structures'][1]['sqft'])

    def test_partial_column_row_not_shifted(self):
        text = META+'Report Summary\nStructure #1 Structure #2 All Structures\nHips (ft) | 0 | N/A | 8\n'
        report = parse_eagleview(text)
        self.assertIsNone(report['structures'][1]['hip'])
        self.assertIsNone(report['structures'][2]['hip'])
        self.assertTrue(any('Ambiguous Hips' in w for w in report['warnings']))

    def test_notes_end_each_structure_not_the_entire_page(self):
        text = META+'Report Summary\nStructure #1\n'+ONE+'\nNotes\nHips = 999 ft\nStructure #2\n'+TWO+'\nNotes\nHips = 777 ft\n'
        report = parse_eagleview(text)
        self.assertEqual(report['structures'],parse_eagleview(MULTI)['structures'])
        self.assertEqual(report['warnings'], [])


if __name__ == '__main__':
    unittest.main()
