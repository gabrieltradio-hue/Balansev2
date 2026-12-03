-- Price Market update for a Supabase project made before the Price Market was built.
-- Run it once in Supabase: SQL Editor, paste this file, Run. Running it again changes nothing.
-- (A new project gets all of this from schema.sql.)

alter table price_records add column if not exists price_kind text not null default 'supplier';
alter table price_records add column if not exists units_per_price_unit numeric not null default 1;
alter table price_records add column if not exists note text;
alter table price_records add column if not exists created_at timestamptz default now();

do $$ begin
    alter table price_records add constraint price_kind_known check (price_kind in ('supplier', 'market'));
exception when duplicate_object then null; end $$;
do $$ begin
    alter table price_records add constraint units_per_price_unit_positive check (units_per_price_unit > 0);
exception when duplicate_object then null; end $$;

alter table price_records enable row level security;

-- every member of the business reads and records its prices; only the owner deletes one (as with sales)
drop policy if exists "prices: members read"   on price_records;
drop policy if exists "prices: members add"    on price_records;
drop policy if exists "prices: owner deletes"  on price_records;
create policy "prices: members read"   on price_records for select to authenticated using (public.my_product(product_id));
create policy "prices: members add"    on price_records for insert to authenticated with check (public.my_product(product_id));
create policy "prices: owner deletes"  on price_records for delete to authenticated using (public.my_product(product_id) and public.is_owner());

grant select, insert, update, delete on table price_records to authenticated;
grant usage, select on all sequences in schema public to authenticated;
