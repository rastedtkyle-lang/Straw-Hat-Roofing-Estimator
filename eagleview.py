"""Conservative EagleView summary parsing; never backfill structures from totals."""
import re
import unicodedata
import math

NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
FIELDS = {
    "sqft": ("Roof area", r"(?:Total\s+(?:Roof\s+)?Area|Roof\s+Area)(?:\s*\(All\s+Pitches\))?"),
    "ridge": ("Ridges", r"(?:Total\s+)?Ridges?(?:\s+Length)?"),
    "hip": ("Hips", r"(?:Total\s+)?Hips?(?:\s+Length)?"),
    "valley": ("Valleys", r"(?:Total\s+)?Valleys?(?:\s+Length)?"),
    "eave": ("Eaves", r"(?:Total\s+)?Eaves?(?:\s*[/&]\s*Starter)?(?:\s+Length)?"),
    "rake": ("Rakes", r"(?:Total\s+)?Rakes?(?:\s+Length)?"),
    "drip": ("Drip edge", r"Drip\s+Edge(?:\s*\(Eaves\s*\+\s*Rakes\))?"),
    "flashing": ("Flashing", r"(?<!Step )(?<!Step\n)\bFlashing"),
    "step": ("Step flashing", r"Step[-\s]+Flashing"),
    "pitch": ("Pitch", r"(?:Predominant\s+)?Pitch"),
    "penetrations": ("Penetrations", r"(?:Total\s+Penetrations|Penetration\s+Count|Number\s+of\s+Penetrations)"),
}
STRUCTURE = r"\b(?:Structure|Building)\s*(?:#|No\.?)?\s*(\d+)\b"
COMBINED = r"(?:Combined(?:\s+(?:Report\s+)?Totals?)?|(?:Totals?\s*[-:]?\s*)?(?:All\s+Structures|All\s+Buildings)|Total\s*\(All\s+Structures\))"
HEADER = re.compile(rf"{STRUCTURE}|{COMBINED}|\bTotals?(?!\s+(?:Penetrations|Area|Roof)\b)(?=[ \t]*(?:$|\n))", re.I | re.M)
# Only explicit measurement assignments are data. Words in pitch/waste
# tables, footnotes, and segment counts must not become new measurements.
LABEL = re.compile("|".join(f"(?P<{key}>{pattern})(?=[\\s†‡�*]*[:=])" for key, (_, pattern) in FIELDS.items()), re.I)
SUMMARY = re.compile(r"^[ \t]*(?:Report\s+Summary|Roof\s+Summary|Measurements?\s+Summary|Roof\s+Measurements)[ \t:]*$", re.I | re.M)
PANEL = re.compile(r'^[ \t]*Lengths,?\s+Areas,?\s+and\s+Pitches[ \t:]*$', re.I | re.M)
EXTENDED = re.compile(r"Extended\s+Coverage(?:\s+2D)?\s+Report", re.I)


def normalize_text(text):
    # Keep page/line boundaries; never perform OCR digit substitutions.
    text = re.sub(r'(?<=\d)[\u00a0\u202f](?=\d{3}(?:\D|$))', '', text)
    text = unicodedata.normalize('NFKC', text).replace('\r\n', '\n').replace('\r', '\n')
    text = text.translate(str.maketrans({'−': '-', '–': '-', '—': '-', '′': "'"}))
    # Canonicalize explicit one-line label/value and unit-header rows.
    aliases = '|'.join(f'(?P<{key}>{pattern})' for key, (_, pattern) in FIELDS.items())
    line_pattern = re.compile(r'^\s*(?:' + aliases + r')\s*(?:\((?P<unit>sq\.?\s*ft\.?|ft2|ft|LF|feet)\))?\s*[†‡�*]*\s*(?:[:=|\t]|\s)\s*(?P<tail>.+)$', re.I)
    lines = []
    for line in text.split('\n'):
        match = line_pattern.fullmatch(line)
        if match:
            key = next((k for k in FIELDS if match.group(k)), None)
            tail = match.group('tail')
            unit = match.group('unit')
            if unit:
                # Unit is explicit in the heading, not inferred from the field.
                cells = re.split(r'\s*\|\s*|\t+|\s{2,}', tail.strip())
                if len(cells) == 1 and re.fullmatch(r'[\d., ]+', tail):
                    cells = tail.split()
                tail = ' | '.join(cell + ' ' + unit if re.fullmatch(NUMBER, cell) else cell for cell in cells)
            if unit or re.match(rf'^(?:{NUMBER}|N/A|[-?])', tail, re.I):
                line = match.group(key) + ' = ' + tail
        lines.append(line)
    return '\n'.join(lines)


def structure_table(text):
    """Convert explicit delimited structure-per-row tables to scoped assignments.

    Do not reconstruct columns from flattened whitespace: missing cells would
    shift values between fields. Such tables stay flagged for manual entry.
    """
    lines = text.splitlines()
    output = []
    columns = None
    for line in lines:
        cells = [cell.strip() for cell in re.split(r'\||\t', line.strip().strip('|'))]
        if len(cells) > 1 and re.fullmatch(r'(?:Structure|Building)(?:\s*(?:#|No\.?))?', cells[0], re.I):
            columns = []
            for cell in cells[1:]:
                unit_match = re.search(r'\((sq\.?\s*ft\.?|ft2|ft|LF|feet)\)', cell, re.I)
                label = re.sub(r'\([^)]*\)', '', cell).strip()
                if label.lower() == 'area':
                    label = 'Roof Area'
                key = next((key for key, (_, pattern) in FIELDS.items() if re.fullmatch(pattern, label, re.I)), None)
                columns.append((key, unit_match.group(1) if unit_match else ''))
            if not any(key for key, _ in columns):
                columns = None
            continue
        if columns and len(cells) == len(columns) + 1 and re.fullmatch(r'\d+|All Structures|Total|Combined', cells[0], re.I):
            output.append('Structure #' + cells[0] if cells[0].isdigit() else 'All Structures')
            for (key, unit), cell in zip(columns, cells[1:]):
                if key:
                    label = {'sqft': 'Total Area', 'penetrations': 'Total Penetrations'}.get(key, FIELDS[key][0])
                    output.append(f'{label} = {cell} {unit}')
            continue
        if columns and len(cells) > 1 and cells[0].isdigit():
            # Retain the identifier but no shifted measurements from a bad row.
            output.append('Structure #' + cells[0])
            output.append('Total Area = N/A')
            continue
        columns = None
        output.append(line)
    return '\n'.join(output)


def extended_summary(text):
    """Property notes may precede a measurement panel in either report family.

    Only exempt Notes followed by the explicit panel heading with no intervening
    measurements or structure headers. Preserve all other summary boundaries.
    """
    pattern = re.compile(r'\n[ \t]*Notes[ \t]*\n(.*?)\n[ \t]*Lengths,?\s+Areas,?\s+and\s+Pitches\b', re.I | re.S)
    def replace(match):
        if LABEL.search(match.group(1)) or HEADER.search(match.group(1)):
            return match.group(0)
        return re.sub(r'\bnotes\b', 'Property notes', match.group(0), count=1, flags=re.I)
    return pattern.sub(replace, text)


def empty_measurements():
    return {key: None for key in FIELDS}


def measurement_regions(text):
    """End each structure's panel at its notes, not the entire multi-block page."""
    text = re.split(r'\n\s*(?:Length Diagram|Area Diagram|Pitch Diagram)\b', text, maxsplit=1, flags=re.I)[0]
    starts = {0, len(text)}
    starts.update(m.start() for m in re.finditer(
        rf'^[ \t]*(?:{STRUCTURE}|{COMBINED})(?:[ \t]+Totals)?[ \t]*$', text, re.I | re.M))
    positions = sorted(starts)
    return '\n'.join(re.split(r'\n\s*(?:Notes|Disclaimer)\b', text[start:end], maxsplit=1, flags=re.I)[0]
                     for start, end in zip(positions, positions[1:]))


def values_for(key, text):
    # A dash, absent value or malformed unit is not a measured zero.
    text = text.strip(" \t\r\n:=†‡*|")
    if key == "pitch":
        pattern = r'(\d+\s*/\s*[1-9]\d*)(?!\d)'
    elif key == "penetrations":
        pattern = rf"({NUMBER})(?![\d./])"
    elif key == "sqft":
        pattern = rf"({NUMBER})\s*(?:sq\.?\s*ft\.?|ft[²2]|square\s+feet)"
    else:
        pattern = rf"({NUMBER})\s*(?:ft\.?\b|LF\b|feet\b|')"
    values = []
    while text:
        match = re.match(pattern, text, re.I)
        if not match:
            break
        value = re.sub(r'\s+', '', match.group(1))
        value = value if key == 'pitch' else float(value.replace(',', ''))
        if key != 'pitch' and not math.isfinite(value):
            return []
        if key == 'penetrations' and not value.is_integer():
            return []
        values.append(value)
        text = text[match.end():].lstrip(' \t\r\n|')
        # Segment counts are annotations, not additional length measurements.
        text = re.sub(r'^\([^)]*\)\.?\s*', '', text)
    return values


def rows(text):
    # Match Step flashing first as a complete label, preventing it from also
    # becoming regular flashing. Stop each value at the next measurement label.
    matches = list(LABEL.finditer(text))
    for index, match in enumerate(matches):
        if re.search(r'(?:Ridges?|Hips?)\s*/\s*$', text[max(0, match.start()-30):match.start()], re.I):
            continue  # Ridges/Hips is not a separate measured hip or ridge length.
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        yield match.lastgroup, text[match.end():end]


def read_block(text):
    result = empty_measurements()
    conflicts = set()
    for key, tail in rows(text):
        values = values_for(key, tail)
        if not values:
            continue
        if len(set(values)) != 1 or (result[key] is not None and result[key] != values[0]):
            conflicts.add(key)
        elif key not in conflicts:
            result[key] = values[0]
    for key in conflicts:
        result[key] = None
    return result, conflicts


def parse_eagleview(text):
    text = normalize_text(text)
    extended = bool(EXTENDED.search(text))
    address = re.search(r"Premium Report\s+\d{1,2}/\d{1,2}/\d{4}\s+(.+?)\s+Report:", text, re.I | re.S)
    if extended:
        address = re.search(r'Extended\s+Coverage\s+2D\s+Report\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}\s+(.+?)\s+Report\s+Details\s+Report:', text, re.I | re.S)
    report_id = re.search(r"Report:\s*([A-Za-z0-9-]+)", text, re.I)
    report = {
        "address": ' '.join(address.group(1).split()) if address else '',
        "report": report_id.group(1) if report_id else '',
        "format": 'Extended Coverage 2D' if extended else 'Premium' if re.search(r'Premium\s+Report', text, re.I) else 'Unknown',
        "structures": {}, "combined": empty_measurements(),
        "warnings": [], "rounding_notes": [],
        "source_pages": [],
    }
    # PDF pages stay separate so a following diagram cannot supply missing data.
    pages = text.split('\f')
    summary_pages = [page for page in pages if SUMMARY.search(page) or PANEL.search(page)]
    if summary_pages:
        sections = [page[SUMMARY.search(page).end():] if SUMMARY.search(page) else page for page in summary_pages]
        report['source_pages'] = [i + 1 for i, page in enumerate(pages) if SUMMARY.search(page) or PANEL.search(page)]
    else:
        sections = [page for page in pages if not re.search(r'(?im)^\s*(?:Length|Area|Pitch|Notes)\s+Diagram\s*$', page)]
        if re.search(STRUCTURE, text, re.I):
            report['warnings'].append('Report Summary heading not found; verify the numbered structure measurements.')
    records = {}
    poisoned = {}

    def add(identifier, data, conflicts=()):
        target = records.setdefault(identifier, empty_measurements())
        bad = poisoned.setdefault(identifier, set())
        bad.update(conflicts)
        for key, value in data.items():
            if value is not None:
                if target[key] is not None and target[key] != value:
                    bad.add(key)
                elif key not in bad:
                    target[key] = value
        for key in bad:
            target[key] = None

    for section in sections:
        section = structure_table(section)
        section = extended_summary(section)
        section = measurement_regions(section)
        headers = list(HEADER.finditer(section))
        if not headers:
            data, conflicts = read_block(section)
            add('combined' if summary_pages and re.search(STRUCTURE, text, re.I) else 1, data, conflicts)
            continue
        # Consecutive headings before the first measurement denote columns.
        first_label = LABEL.search(section)
        column_headers = [h for h in headers if first_label and h.start() < first_label.start()]
        if len({h.group(1) or "combined" for h in column_headers}) > 1:
            if len(column_headers) != len(headers):
                report['warnings'].append('Ambiguous summary table layout; enter the structure measurements manually.')
                for header in headers:
                    add(int(header.group(1)) if header.group(1) else 'combined', empty_measurements())
                continue
            ids = [int(h.group(1)) if h.group(1) else 'combined' for h in column_headers]
            for identifier in ids:
                add(identifier, empty_measurements())
            for key, tail in rows(section[column_headers[-1].end():]):
                values = values_for(key, tail)
                if len(values) != len(ids) or len(set(ids)) != len(ids):
                    report['warnings'].append(f'Ambiguous {FIELDS[key][0]} table row; enter values manually.')
                    for identifier in ids:
                        add(identifier, {}, [key])
                    continue
                for identifier, value in zip(ids, values):
                    add(identifier, {key: value})
        else:
            # Unlabelled values before the first structure may be report totals;
            # they are never inserted into an individual structure.
            prefix, conflicts = read_block(section[:headers[0].start()])
            if any(value is not None for value in prefix.values()):
                add('combined', prefix, conflicts)
            for index, header in enumerate(headers):
                end = headers[index + 1].start() if index + 1 < len(headers) else len(section)
                data, conflicts = read_block(section[header.end():end])
                add(int(header.group(1)) if header.group(1) else 'combined', data, conflicts)
    for identifier, data in records.items():
        if identifier == 'combined':
            report['combined'] = data
        else:
            report['structures'][identifier] = data
        for key in poisoned[identifier]:
            report['warnings'].append(f'{"Combined report" if identifier == "combined" else f"Structure #{identifier}"}: conflicting {FIELDS[key][0]}; no value selected.')
    if not report['structures'] and any(v is not None for v in report['combined'].values()) and not re.search(STRUCTURE, text, re.I):
        # An unsplit report is usable as a whole, never as invented substructures.
        report['structures'][1] = report['combined'].copy()
        report['scope'] = 'whole_report'
        report['warnings'].append('Only whole-report totals are provided. Structure #1 represents the entire report; individual buildings cannot be selected separately.')
    if not report['structures']:
        report['structures'][1] = empty_measurements()
        report['warnings'].append('No unambiguous structure measurements found. Enter measurements manually.')
    if not text.strip():
        report['warnings'].append('No selectable PDF text found. This may be a scanned report; provide a text-enabled PDF or enter measurements manually. OCR is not enabled.')
    for identifier, data in report['structures'].items():
        for key, value in data.items():
            if value is None:
                report['warnings'].append(f'Structure #{identifier}: missing {FIELDS[key][0]}.')
        if all(data[k] is not None for k in ('drip', 'eave', 'rake')):
            difference = abs(data['drip'] - data['eave'] - data['rake'])
            if difference > 1.5:
                report['warnings'].append(f'Structure #{identifier}: drip edge differs from eaves + rakes; verify these measurements.')
        if data['sqft'] == 0:
            report['warnings'].append(f'Structure #{identifier}: roof area is zero; verify this measurement.')
    for key, combined in report['combined'].items():
        if key == 'pitch' or combined is None:
            continue
        values = [data[key] for data in report['structures'].values()]
        if any(value is None for value in values):
            continue
        summed = sum(values)
        difference = abs(summed - combined)
        # EagleView notes that per-structure values are rounded separately.
        # Allow up to one printed unit per structure (including upward rounding).
        tolerance = 0 if key == 'penetrations' else len(values)
        if difference > tolerance:
            report['warnings'].append(f'{FIELDS[key][0]}: structure sum {summed:g} differs from combined total {combined:g}; verify the structures.')
        elif difference:
            report['rounding_notes'].append(f'{FIELDS[key][0]}: structure sum {summed:g}, combined total {combined:g} (within rounding tolerance). Using the structure sum.')
    report['warnings'] = list(dict.fromkeys(report['warnings']))
    return report


def aggregate_structures(report, structures):
    result = {key: sum(data[key] for data in structures.values()) for key in FIELDS if key != 'pitch'}
    pitches = set(data['pitch'] for data in structures.values())
    result['pitch'] = next(iter(pitches)) if len(pitches) == 1 else '; '.join(
        f'Structure #{identifier}: {data["pitch"]}' for identifier, data in structures.items())
    result['squares'] = result['sqft'] / 100
    result.update(address=report['address'], report=report['report'])
    return result
