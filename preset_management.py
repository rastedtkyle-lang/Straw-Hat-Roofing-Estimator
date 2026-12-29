"""Preset management lives on its own screen, separate from estimating."""
from material_presets import PRICE_FIELDS, PresetError, bundles_per_square, display_name, name_column


def render_management(st, store, rows):
    st.title('Material Pricing Presets')
    if not store.can_edit():
        st.info('Sign in with an authorized preset-editor account to create or edit presets.')
        with st.form('preset_sign_in', clear_on_submit=True):
            email = st.text_input('Editor email')
            password = st.text_input('Editor password', type='password')
            sign_in = st.form_submit_button('Sign in')
        if sign_in:
            try:
                store.sign_in(email, password)
            except PresetError as error:
                st.error(str(error))
            else:
                st.rerun()
        return
    if st.button('Sign out of preset management'):
        try:
            store.sign_out()
        except PresetError as error:
            st.error(str(error))
        finally:
            st.session_state.pop('_preset_client', None)
        st.rerun()
    if st.session_state.pop('_preset_saved', False):
        st.success('Preset saved to Supabase.')
    action = st.radio('Preset action', ['Edit preset', 'Create preset'])
    create = action == 'Create preset'
    if rows:
        ids = [row['id'] for row in rows]
        by_id = {row['id']: row for row in rows}
        identifier = st.selectbox('Copy prices from' if create else 'Preset to edit', ids,
                                  format_func=lambda value: display_name(by_id[value]), key='managed_preset_id')
        template = by_id[identifier]
    else:
        if not create:
            st.info('No presets are available. Choose Create preset to enter one.')
            return
        template = {'name': ''}
        identifier = 'new'
    revision = st.session_state.get('_preset_form_revision', 0)
    form_key = f'pricing_preset_{action}_{identifier}_{revision}'
    # Keep the original edit snapshot across reruns to detect concurrent edits.
    if st.session_state.get('_preset_form_key') != form_key:
        st.session_state['_preset_form_key'] = form_key
        st.session_state['_preset_original'] = template.copy()
    original = st.session_state['_preset_original']
    try:
        column = name_column(original)
        initial_count = None if create else bundles_per_square(original)
    except PresetError as error:
        st.error(str(error))
        initial_count = None
        column = 'name' if 'name' in original else 'preset_name'
    with st.form(form_key):
        name = st.text_input('Preset name', value='' if create else str(original.get(column) or ''), key=f'{form_key}_name')
        count = st.number_input('Bundles per square', min_value=1, max_value=2147483647,
                                value=initial_count, step=1, key=f'{form_key}_bundles',
                                help='Required. Enter a positive whole number, such as 3, 4, or 5.')
        prices = {}
        for _, price_column, label in PRICE_FIELDS:
            value = original.get(price_column)
            prices[price_column] = st.number_input(label, min_value=0.0,
                                                  value=float(value) if value is not None else None,
                                                  step=0.50, format='%.2f', key=f'{form_key}_{price_column}')
        save = st.form_submit_button('Save preset')
    if save:
        try:
            store.save(original, name, count, prices, create=create)
        except PresetError as error:
            st.error(str(error))
        else:
            st.session_state['_preset_form_revision'] = revision + 1
            st.session_state['_preset_saved'] = True
            st.rerun()
