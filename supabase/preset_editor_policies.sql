-- REVIEW-ONLY reference for the EXISTING public.material_presets table.
-- Not executed by the application. Review existing grants/policies first.
-- Does not create tables, replace saved rows, or change any material prices.
-- A trusted administrator must provision Supabase Auth users and set
-- app_metadata.can_manage_material_presets = true (JSON boolean).
-- Existing bundles_per_square schema/constraint is intentionally unchanged.

begin;
alter table public.material_presets enable row level security;
revoke insert, update, delete on public.material_presets from anon;
grant select on public.material_presets to anon, authenticated;
grant insert, update on public.material_presets to authenticated;

-- These names must be unused. If they already exist, inspect them before
-- editing this script; do not drop unrelated policies or weaken their checks.
create policy material_presets_estimator_read
on public.material_presets for select to anon, authenticated using (true);

-- Restrictive guards also constrain existing permissive write policies.
create policy material_presets_editor_insert_guard
on public.material_presets as restrictive for insert to public
with check (coalesce((select auth.jwt())->'app_metadata'->'can_manage_material_presets' = 'true'::jsonb, false));
create policy material_presets_editor_update_guard
on public.material_presets as restrictive for update to public
using (coalesce((select auth.jwt())->'app_metadata'->'can_manage_material_presets' = 'true'::jsonb, false))
with check (coalesce((select auth.jwt())->'app_metadata'->'can_manage_material_presets' = 'true'::jsonb, false));
create policy material_presets_no_delete_guard
on public.material_presets as restrictive for delete to public using (false);

create policy material_presets_editor_insert
on public.material_presets for insert to authenticated
with check (coalesce((select auth.jwt())->'app_metadata'->'can_manage_material_presets' = 'true'::jsonb, false));
create policy material_presets_editor_update
on public.material_presets for update to authenticated
using (coalesce((select auth.jwt())->'app_metadata'->'can_manage_material_presets' = 'true'::jsonb, false))
with check (coalesce((select auth.jwt())->'app_metadata'->'can_manage_material_presets' = 'true'::jsonb, false));
commit;

-- If id uses a sequence and inserts fail for lack of sequence privileges,
-- inspect that existing sequence and grant authenticated USAGE on it only.
-- No sequence name or schema is guessed here.
