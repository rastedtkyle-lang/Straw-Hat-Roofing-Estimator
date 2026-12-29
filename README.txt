STRAW HAT ROOFING ESTIMATOR — iPHONE WEB APP

This is a Streamlit web app designed to run in Safari after deployment.

WHAT IT DOES
- Upload an EagleView Premium Report PDF from an iPhone.
- Extract roof area, squares, pitch, penetrations, ridge, hip, valley, rake, eave/starter, drip edge, flashing and step flashing.
- Let you review/edit measurements.
- Apply your own pricing.
- Enter customer information.
- Generate an estimate and download a printable HTML proposal.

DEPLOYMENT
The easiest route is Streamlit Community Cloud:
1. Create/sign into a GitHub account.
2. Create a new repository, e.g. straw-hat-roofing-estimator.
3. Upload the application Python modules and requirements.txt. Configure secrets through Streamlit; do not upload customer PDFs or real secrets.
4. Go to https://share.streamlit.io and sign in with GitHub.
5. Create App → choose your repository → app.py → Deploy.
6. Streamlit gives the app a streamlit.app URL that opens in Safari.

SUPABASE MATERIAL PRESETS
- The app connects only to the existing public.material_presets table. It does not create a replacement database, seed presets, delete rows, or overwrite the existing Tamko (Gulf Eagle) preset.
- Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in Streamlit Secrets (no section heading). For local development use .streamlit/secrets.toml, which is ignored by Git. For hosting use the Streamlit app's secret settings. Never commit real values.
- Use a publishable key or legacy anon key. Secret/service-role keys are rejected because they bypass Row Level Security (RLS).
- No local Supabase secrets were available during implementation. The live schema, saved rows, Auth users, and RLS policies must be verified in the existing project before deployment. No live database changes have been made.

SCHEMA AND BACKWARD COMPATIBILITY
- Rows require an id column and either name or preset_name. The prior integration used the existing price columns below; no renaming or migration of saved prices is performed:
  shingles_price, starter_price, ridge_cap_price, underlayment_price, ice_water_price,
  drip_edge_price, step_flashing_price, shingle_nails_price, ridge_hip_nails_price,
  wet_patch_price, hidden_valley_price, w_valley_price, delivery_price,
  cap_staples_price, staples_price.
- bundles_per_square uses your existing int4 NOT NULL DEFAULT 3 CHECK (bundles_per_square > 0) column. Missing fields in legacy read responses default to 3 without writing anything. Explicit invalid values stop estimation.
- Editing patches only changed fields on the selected id. Hidden fields, including sheathing_price and misc_roof_penetrations_price, remain unchanged. Creation can copy these known inactive price columns from the selected template but does not add those products to estimating.
- If the real table has other required columns without defaults, inspect them before creating presets; failed inserts produce an error, never a replacement table or fallback save.

PRESET MANAGEMENT AND ACCESS CONTROL
- Select Manage material presets in the sidebar to create or edit presets. This is a separate screen from estimating.
- Create/invite authorized users in the existing project's Supabase Auth administration. Set app_metadata.can_manage_material_presets to the JSON boolean true through a trusted administrator. Do not put this permission in user_metadata, which users can edit themselves. There is no public sign-up or self-granting editor role in this app.
- The editor signs in with Supabase Auth email/password. The app verifies the user with auth.get_user() when showing management and again before every write. Auth clients are stored per Streamlit session and never globally cached/shared.
- Database RLS is mandatory: the UI alone cannot secure direct API requests. Review supabase/preset_editor_policies.sql against the existing schema and policies, then have a database administrator apply it if appropriate. It provides restrictive write guards as well as explicit editor permissions, without deleting presets. It has NOT been executed by this change.
- Anonymous and authenticated estimating users need SELECT permission and a SELECT RLS policy. Only editors should have INSERT/UPDATE access. Test anonymous, signed-in non-editor, and editor requests directly against Supabase before deployment. The app does not support deleting presets.
- The SQL reference permits all estimating users to read material prices. Review this read-access decision for your deployment. Service-role credentials must never be used by this app.
- No email/password or raw connection exceptions are displayed or logged by application code. Password inputs clear after submission.

USING PRESETS
- Select a preset in Material Pricing. Saved prices and bundles per square reload automatically when you switch presets or their saved values change. Existing estimate-only price inputs remain editable; they do not save to the database.
- The bundled quantity setting appears only in management. A new preset starts with a blank Bundles per square field and cannot save until a positive whole number is entered. Editing loads the saved value. Values such as 3, 4, 5, and other positive int4 values are accepted.
- Shingle bundles = ceil(actual roof squares * (1 + waste percent / 100) * preset bundles per square). Decimal arithmetic avoids extra bundles due to binary floating-point artifacts. Shingle cost = bundles * selected price per bundle.
- Bundles per square is not shown in the customer proposal. Calculated shingle bundles remain in the internal material breakdown.
- Starter remains eaves-only. Other material quantity formulas, labor, extraction, and tax rules are unchanged. Drip-edge, step-flashing, and ridge/hip-nail prices now come from their existing preset columns rather than hardcoded prices.
- Material sales tax remains an estimate-level setting; it is not silently added to the database schema. It is applied once to the material subtotal, including the selected preset's delivery price.
- Every rerun reads presets fresh; saves report success only after the database returns the saved row. Edits use original-value filters to reject concurrent changes rather than silently overwrite them. If a save is unconfirmed, refresh and check the database before retrying.

VERIFICATION
- Server logs include preset_diagnostic entries for client initialization, failed SELECT requests, and invalid preset fields. They contain only operation, exception class, structured PostgreSQL/PostgREST error code, HTTP status when exposed by the SDK, package versions, and known field names/reasons. Raw exception text, tracebacks, URLs, headers, tokens, and row values are excluded. Do not enable HTTP debug logging to troubleshoot credentials.
- For a deployed read failure, inspect Streamlit server logs for operation=select_material_presets. PGRST301 indicates a JWT-related error; 42501 indicates insufficient privilege; PGRST205 indicates a table/schema-cache lookup problem. Codes/status can be unavailable when the SDK does not expose them. Use the logged package versions to check the deployed environment; requirements permits Supabase 2.x and the app delegates API-key/session headers to that SDK.
- A successful SQL Editor SELECT under anon does not test the Data API endpoint, project/key pairing, API exposure/schema cache, network connection, or deployed SDK. The app queries material_presets with select('*') using the SDK default public schema. No database configuration changes are applied automatically.
- SUPABASE_URL must be the project root HTTPS URL, not a /rest/v1 endpoint. Surrounding secret whitespace and a trailing URL slash are normalized. Active prices that are missing/NULL/invalid stop estimation with field diagnostics rather than guessing a price; zero prices and unused nullable columns are preserved. A query failure occurs before this validation.
- Run all offline tests with: python -m unittest discover -v
- Tests use a Supabase test double only. They cover persistence requests, validation, authorization, editing, legacy rows, switching, calculation totals and the existing estimator suite. They do not prove live RLS configuration or deployed connectivity.
- Before deployment verify the actual saved Tamko prices, 3/4/5-bundle calculations, user permissions, saving/reloading in a new browser session, and rejected non-editor API writes.
- This MVP does not save jobs/customers between sessions.
