"""Existing Supabase material_presets access; no local database or auto-seeding."""
import base64
import json
import math
import logging
import re
from importlib.metadata import version, PackageNotFoundError
from urllib.parse import urlparse

LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)


def log_diagnostic(operation, error=None, *, field=None, reason=None):
    """Log metadata only: backend messages/details/tracebacks may contain secrets."""
    code = getattr(error, 'code', None)
    # PostgREST and PostgreSQL codes only; never stringify arbitrary error data.
    code = code if isinstance(code, str) and re.fullmatch(r'(?:PGRST\d{3}|[0-9A-Z]{5})', code) else 'unavailable'
    status = getattr(error, 'status_code', None)
    if status is None:
        status = getattr(getattr(error, 'response', None), 'status_code', None)
    status = status if type(status) is int and 100 <= status <= 599 else 'unavailable'
    packages = {}
    for package in ('supabase', 'postgrest', 'httpx'):
        try:
            installed = version(package)
            packages[package] = installed if re.fullmatch(r'[0-9A-Za-z.+-]{1,40}', installed) else 'unknown'
        except PackageNotFoundError:
            packages[package] = 'not-installed'
    exception = type(error).__name__ if error is not None else 'none'
    exception = exception if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}', exception) else 'unknown'
    LOGGER.log(logging.ERROR if error is not None or reason else logging.INFO,
               'preset_diagnostic operation=%s exception=%s api_code=%s http_status=%s field=%s reason=%s versions=%s',
               operation, exception, code, status, field or '-', reason or '-', packages)

# App state key, existing database column, management label.
PRICE_FIELDS = [
    ('shingles_material', 'shingles_price', 'Shingles / bundle'),
    ('ridge_material', 'ridge_cap_price', 'Hip & Ridge / bundle'),
    ('starter_material', 'starter_price', 'Starter / 100-LF bundle'),
    ('ice_water_material', 'ice_water_price', 'Eave Guard / Ice & Water / 65-LF roll'),
    ('underlayment_material', 'underlayment_price', 'Synthetic underlayment / 10-square roll'),
    ('hidden_valley_material', 'hidden_valley_price', 'Hidden Valley flashing / 50 LF roll'),
    ('w_valley_material', 'w_valley_price', 'W-Valley / 10-ft piece'),
    ('shingle_nails_material', 'shingle_nails_price', '1-1/4" shingle nails / box'),
    ('cap_staples_material', 'cap_staples_price', 'Cap staples / unit'),
    ('staples_material', 'staples_price', 'Regular staples / unit'),
    ('wet_patch_material', 'wet_patch_price', 'Henry Wet Patch / tube'),
    ('delivery_material', 'delivery_price', 'Delivery / job'),
    ('drip_edge_material', 'drip_edge_price', 'Drip edge / piece'),
    ('step_flashing_material', 'step_flashing_price', 'Step flashing / piece'),
    ('ridge_nails_material', 'ridge_hip_nails_price', '2" ridge/hip nails / roll'),
]


class PresetError(ValueError):
    """Safe message that may be shown to users; never wrap raw backend errors."""


def positive_whole_number(value):
    # Do not silently truncate decimals, accept booleans, or default on save.
    if value is None or isinstance(value, bool):
        raise PresetError('Bundles per square is required and must be a positive whole number.')
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        number = float('nan')
    if not math.isfinite(number) or not number.is_integer() or not 1 <= number <= 2147483647:
        raise PresetError('Bundles per square must be a positive whole number within the int4 range.')
    return int(number)


def bundles_per_square(row):
    # Old rows can omit the new field. A present but invalid value is an error.
    try:
        return positive_whole_number(row.get('bundles_per_square', 3))
    except PresetError:
        log_diagnostic('validate_row', field='bundles_per_square', reason='null' if row.get('bundles_per_square') is None else 'invalid')
        raise


def price_value(value, label):
    try:
        price = float(value)
    except (ValueError, TypeError, OverflowError):
        price = float('nan')
    if isinstance(value, bool) or not math.isfinite(price) or price < 0:
        raise PresetError(f'{label} needs a valid nonnegative price.')
    return price


def preset_prices(row):
    prices = {}
    for key, column, label in PRICE_FIELDS:
        try:
            prices[key] = price_value(row.get(column), label)
        except PresetError:
            reason = 'missing' if column not in row else 'null' if row[column] is None else 'invalid'
            log_diagnostic('validate_row', field=column, reason=reason)
            raise
    return prices


def name_column(row):
    if 'name' in row:
        return 'name'
    if 'preset_name' in row:
        return 'preset_name'
    raise PresetError('The material_presets table needs a name or preset_name column.')


def display_name(row):
    return str(row.get('name') or row.get('preset_name') or f"Preset {row.get('id', '')}")


def connect_presets(config, factory):
    try:
        url = config['SUPABASE_URL']
        key = config['SUPABASE_PUBLISHABLE_KEY']
    except Exception:
        raise PresetError('Configure SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in Streamlit Secrets to connect to the existing material_presets table.') from None
    url = url.strip().rstrip('/') if isinstance(url, str) else url
    key = key.strip() if isinstance(key, str) else key
    if not isinstance(url, str) or urlparse(url).scheme != 'https' or not urlparse(url).netloc:
        raise PresetError('SUPABASE_URL must be the HTTPS URL of the existing Supabase project.')
    parsed = urlparse(url)
    if parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise PresetError('SUPABASE_URL must be the project root HTTPS URL, without an API path, query, or credentials.')
    # Restrict the credential type so the app cannot accidentally bypass RLS.
    anon = False
    if isinstance(key, str) and key.count('.') == 2:
        try:
            payload = key.split('.')[1]
            claims = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
            anon = isinstance(claims, dict) and claims.get('role') == 'anon'
        except (ValueError, TypeError, UnicodeError):
            pass
    if not isinstance(key, str) or not (key.startswith('sb_publishable_') or anon):
        raise PresetError('Use a Supabase publishable or legacy anon key, never a secret or service-role key.')
    try:
        client = factory(url, key)
        log_diagnostic('initialize_publishable' if key.startswith('sb_publishable_') else 'initialize_anon')
        return client
    except Exception as error:
        log_diagnostic('initialize', error)
        raise PresetError('Could not connect to Supabase. Check the project URL and publishable key.') from None


class PresetStore:
    def __init__(self, client):
        self.client = client

    def list_presets(self):
        try:
            rows = self.client.table('material_presets').select('*').execute().data
        except Exception as error:
            log_diagnostic('select_material_presets', error)
            raise PresetError('Unable to read material_presets. Check the connection and SELECT permissions/RLS policies.') from None
        if not isinstance(rows, list) or any(not isinstance(row, dict) or row.get('id') is None for row in rows):
            log_diagnostic('validate_response', reason='invalid_rows_or_missing_id')
            raise PresetError('Preset rows must have a stable id column.')
        return rows

    def can_edit(self):
        try:
            user = self.client.auth.get_user().user
            return bool(user and user.app_metadata.get('can_manage_material_presets') is True)
        except Exception:
            return False

    def sign_in(self, email, password):
        try:
            self.client.auth.sign_in_with_password({'email': email.strip(), 'password': password})
        except Exception:
            raise PresetError('Sign-in failed. Check your credentials and Supabase Auth configuration.') from None
        if not self.can_edit():
            self.sign_out()
            raise PresetError('This account is not authorized to manage material pricing presets.')

    def sign_out(self):
        try:
            self.client.auth.sign_out()
        except Exception:
            raise PresetError('Could not sign out. Close this session and sign in again.') from None

    def save(self, original, name, bundle_count, prices, create=False):
        # Authorize again at write time, not just when the form was displayed.
        if not self.can_edit():
            raise PresetError('An authorized preset editor must sign in before saving.')
        name = str(name or '').strip()
        if not name:
            raise PresetError('Preset name is required.')
        count = positive_whole_number(bundle_count)
        name_key = name_column(original)
        validated = {column: price_value(prices.get(column), label) for _, column, label in PRICE_FIELDS}
        payload = {name_key: name, 'bundles_per_square': count, **validated}
        if create:
            # Copy known inactive prices from the chosen template, without
            # adding those products to the estimator or changing existing rows.
            for column in ('sheathing_price', 'misc_roof_penetrations_price'):
                if column in original:
                    payload[column] = original[column]
        else:
            if original.get('id') is None:
                raise PresetError('Cannot edit a preset without its id.')
            # Patch only actual edits, preserving unrelated and hidden columns.
            payload = {k: v for k, v in payload.items() if original.get(k) != v or k not in original}
            if not payload:
                return original
        try:
            table = self.client.table('material_presets')
            if create:
                response = table.insert(payload).execute()
            else:
                query = table.update(payload).eq('id', original['id'])
                # Optimistic concurrency: do not overwrite a changed value
                # when this form was opened from an older database snapshot.
                for column in payload:
                    if column in original:
                        query = query.is_(column, 'null') if original[column] is None else query.eq(column, original[column])
                response = query.execute()
            rows = response.data
        except Exception:
            raise PresetError('Preset save failed. Check write permissions, RLS policies, required columns, and the bundles_per_square constraint. No success was confirmed; refresh before retrying.') from None
        if not rows or len(rows) != 1:
            raise PresetError('Save was not confirmed. The preset may have changed or access may be denied. Refresh before retrying.')
        return rows[0]


def activate_preset(state, row):
    """Reset estimate overrides when the selected ID or saved prices change."""
    prices = preset_prices(row)
    count = bundles_per_square(row)
    fingerprint = (str(row['id']), count, tuple(prices.items()))
    if state.get('_active_preset') != fingerprint:
        state.setdefault('prices', {}).update(prices)
        for key, value in prices.items():
            state[f'{key}_price'] = value
        state['_active_preset'] = fingerprint
    return count
