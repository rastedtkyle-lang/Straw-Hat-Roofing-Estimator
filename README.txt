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
- No local Supabase secrets were available during implementation. The owner has since confirmed successful live testing in the deployed app (see the dated verification results below). This documentation review made no production database or configuration changes.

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
- Database RLS is mandatory: the UI alone cannot secure direct API requests. The existing production policies have passed the owner-reported security tests below. supabase/preset_editor_policies.sql is a reference, not an automatic migration or a requirement to replace the working policies. It has NOT been executed by this review.
- Anonymous and authenticated estimating users need SELECT permission and a SELECT RLS policy. Only editors should have INSERT/UPDATE access. Repeat access-control checks after any future authorization or policy changes. The app does not support deleting presets.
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
- Repeat the live preset and access-control checks after future integration changes; the completed checks are recorded below.
- This MVP does not save jobs/customers between sessions.

EAGLEVIEW REPORT FORMATS (INITIAL TWO-SAMPLE VERIFICATION)
- Automatically recognizes Premium Report and Extended Coverage 2D Report headings. Both use explicit summary measurement assignments; pitch/waste tables and diagrams are not substitutes for missing summary measurements.
- Extended Coverage summaries can place property Notes before Lengths, Areas and Pitches. The parser preserves this measurement panel while retaining the existing trailing-notes/disclaimer boundaries. The Extended Coverage cover format also supplies report/address metadata without confusing preparer contact details with the property.
- Numbered structures in blocks or column tables remain separately selectable. Combined report totals are never copied into individual structures or added again. Repeated summaries are not double counted; missing/conflicting values require manual review and entry. Reports without separate structure measurements cannot be split into invented structures.
- Local verification against the supplied Extended Coverage PDF found: roof area 3,105 sq ft (31.05 squares), ridges 119 ft, hips 0 ft, valleys 75 ft, rakes 161 ft, eaves 146 ft, drip edge 307 ft, flashing 6 ft, step flashing 33 ft, and pitch 5/12. Penetrations are not provided and remain blank, requiring manual entry before estimating. The report recommends field verification; its 31.33-square waste-table entry is not used instead of actual area / 100.
- The supplied Premium PDF still extracts two structures with areas 3,816 and 1,210 sq ft. All pre-existing parser outputs were compared to the committed parser and remained identical, including four combined-versus-structure rounding notes. The selected-structure sum remains 5,026 sq ft rather than substituting the combined rounded 5,027 sq ft.
- Six new regression tests cover Extended Coverage measurements, missing data, manual entry, unrelated page/table exclusion, multiple structures, repeated summaries, and unchanged Premium boundaries. All 74 automated tests passed. Actual PDF extraction was checked separately with pypdf, and the relevant summary pages were visually inspected.
- Fixtures contain synthetic metadata and measurement-only examples. Customer PDFs, property addresses, report identifiers, contact details, and coordinates were not added to the repository. Tests do not require the original PDFs.
- Limitations: scanned/image-only reports require manual entry (no OCR); unrecognized or ambiguous layouts may need manual correction. Multi-structure Extended Coverage coverage is tested with synthetic layouts because the supplied Extended Coverage sample contains only one unnumbered summary. Roofing formulas, prices, labor, Supabase integration, and security policies are unchanged.

LAYOUT-INDEPENDENT EXTRACTION REVIEW — 2026-12-30
- Reviewed all six available local EagleView sample PDFs (five titled Premium and one Extended Coverage 2D), including four additional samples. No unrelated documents were read. Relevant summary/continuation pages were visually inspected, and pypdf extraction was compared with the parser results.
- Extraction now has reusable normalization, explicit table conversion, scope-aware merging, and validation stages. It scans every PDF page for summary-heading variants or Lengths, Areas and Pitches panels, including continuation pages without a repeated summary heading. No page numbers are hardcoded. source_pages records the discovered summary/panel pages for diagnostics.
- Handles singular/plural and total/length label variants, Building/Structure identifiers, wrapped and hyphenated labels, colon/equals/explicit label-value rows, footnote markers, Unicode spacing, square-foot and linear-foot unit variants, and units declared in row headers. It never replaces OCR-confusable letters with digits or assumes unlabeled numbers are feet.
- Supports structure blocks, measurement-per-row column tables, and explicit pipe/tab-delimited structure-per-row tables. Missing cells and malformed rows cannot shift measurements into another structure. Completely flattened tables without reliable column boundaries still require manual correction rather than reconstruction by guesswork.
- Leading property Notes are handled independently of report family when followed by an explicit measurement panel. Trailing notes, diagrams, pitch/waste tables, segment counts, and unrelated numbers cannot supply missing measurements. Ridges/Hips combined labels are not treated as individual ridge or hip lengths. Negative, non-finite, invalid-pitch, and fractional-penetration values remain missing.
- Reports with only All Structures totals are now usable as a clearly flagged whole-report estimate. The existing Structure #1 review slot represents the entire report in this case; the warning requires acknowledgement and explains that individual buildings cannot be selected separately. These totals are not allocated to invented buildings. When numbered structures exist, combined totals are never used to fill their missing values or counted again.
- Existing cross-checks retain conflicting-field rejection, drip edge versus eaves + rakes verification, zero-area warnings, exact penetration-count comparison, and rounding-tolerant individual-versus-combined totals. All measurements remain manually editable through the existing review screen.
- Actual PDF verification: selected-structure/whole-report areas were 5,026; 2,210; 6,727; 2,696; 1,672; and 3,105 sq ft. The 5,026-sq-ft report still has two structures. The four newly supported whole-report layouts have explicit scope warnings. Penetrations are absent in four samples and stay blank; the 6,727-sq-ft continuation report explicitly supplies 5. The previously working Premium and Extended Coverage samples retain identical measurements, metadata, warnings, and rounding notes.
- Added 22 synthetic regression tests, including the four additional measurement-only sample cases, reordered/continuation pages, scope isolation, notes between multiple structures on one page, missing/invalid values, table orientations, unit/label variants, and scanned-text detection. All 96 automated tests passed. Tests run offline and do not require customer files or database access.
- Changed only the extraction module, its new tests, and documentation. Application calculations, pricing, waste rules, labor, Supabase, security policies, and customer estimate rendering are unchanged. No production database operations were performed. No PDFs, addresses, contact information, coordinates, report identifiers, or credentials were added to the changes.

OCR EVALUATION — NOT ENABLED
- Empty text produces an explicit scanned-report/manual-entry warning. Text detection alone does not prove a PDF is scanned: mixed image/text documents and damaged text layers still need review. No automatic OCR or external service has been added.
- A local fallback could render pages with pypdfium2, run the Tesseract executable with English traineddata through a Python wrapper or subprocess, then feed the recognized text into the same scoped parser. This would add Python/system deployment dependencies, CPU/memory use, and processing latency; it would not require a per-page external API fee. Streamlit hosting compatibility and resource limits must be tested before enabling it.
- OCRmyPDF is another local option for generating a searchable text layer, with additional dependencies including Tesseract and its rendering/PDF toolchain. See its installation guide: https://ocrmypdf.readthedocs.io/en/stable/installation.html
- Table OCR needs particular care: Tesseract documents limitations with table recognition and segmentation. OCR-derived numbers should retain page provenance, require user confirmation, and be tested on sanitized scanned samples before use in estimates. See https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html
- No external OCR provider was selected, priced, called, or authorized to receive customer documents. Any future external service requires a separate dependency/cost/privacy review before implementation.
- Recommended next improvements: gather sanitized scanned and unusual table examples, add coordinate-aware PDF table extraction for layouts whose text loses column boundaries, and evaluate local OCR against those fixtures. Do not silently recover ambiguous structure assignments.

LIVE VERIFICATION REPORTED BY THE OWNER — 2026-12-30
- Preset creation and retrieval work against the existing Supabase database.
- Shingle calculations passed with 3, 4, and 5 bundles per square.
- Material costs, sales tax, and estimate totals update correctly.
- All four unauthorized creation and editing security tests passed. The individual test procedures were not supplied in this review, so no additional coverage is implied.
- Authorized editing was tested through the deployed Streamlit app.
- These results were reported by the owner, not independently rerun against production during this documentation review. The earlier connection failure is not currently reproduced by the reported live tests; its original cause has not been established here.

AUTOMATED VERIFICATION AND CODE REVIEW — 2026-12-30
- Reviewed main at c825f60. The working tree was clean before this README update and matched the locally recorded origin/main; the remote was not fetched during this review.
- Ran the entire automated suite with python -m unittest discover -q: 64 tests passed. These tests use offline Streamlit/Supabase doubles and are separate from the owner-reported live verification above.
- No functional code, roofing formulas, database records, credentials, or security policies were changed by this review. Only this README was updated; nothing was committed or pushed.
- The review found that negative waste could produce negative shingle quantities and costs. This issue is addressed by the subsequent validation update below.
- Diagnostic coverage improvement: failed sign-in and save operations still return safe generic errors without the structured server diagnostics used for failed reads. Consider extending the same metadata-only logging to those operations, without logging credentials or row values.
- Reproducibility improvement: requirements.txt allows any Supabase 2.x release. Record and pin the version proven in the deployed environment before a future dependency update; no dependency versions were changed here.

WASTE VALIDATION UPDATE — 2026-12-30
- Shingle waste accepts zero and positive finite percentages only. The input has a zero minimum, and a separate guard before calculation rejects negative, NaN, infinite, or missing values with a clear error. Invalid values cannot produce material quantities, totals, or an exported proposal.
- The default remains 6%. Manually entering 8% for a hip roof remains supported. The existing code does not automatically select 8% based on hip measurements; this update does not add that behavior.
- Added four automated tests covering the input minimum/default, zero and positive boundaries, negative/non-finite rejection even when widget limits are bypassed, and 8% hip-roof waste without changing other material quantities or labor.
- Full automated suite after this update: 68 tests passed. No other roofing calculations, prices, database records, security policies, or dependency versions changed. This update has not been committed or pushed.
