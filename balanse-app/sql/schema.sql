-- BALANSE database schema for Supabase (PostgreSQL).
-- Run this once: Supabase dashboard > SQL Editor > New query > paste > Run.
-- It is safe to run again; it does not delete data.

-- 0. Stores -----------------------------------------------------------------
-- Each store is a separate inventory: its own products, sales, stock records, alerts and settings.
create table if not exists stores (
    id          bigint generated always as identity primary key,
    name        text        not null,
    created_at  timestamptz not null default now()
);
create unique index if not exists stores_name_unique on stores (lower(name));
-- every project needs at least one store; existing data is moved into it below
insert into stores (name) select 'Main store' where not exists (select 1 from stores);

-- 1. Products ---------------------------------------------------------------
create table if not exists products (
    id              bigint generated always as identity primary key,
    store_id        bigint      references stores (id) on delete cascade,
    name            text        not null,
    category        text        not null,
    current_stock   numeric     not null check (current_stock >= 0),
    unit_cost       numeric     not null check (unit_cost >= 0),
    lead_time_days  integer     not null check (lead_time_days >= 0),
    is_demo         boolean     not null default false,   -- no longer used: the app has no demonstration data (kept so older data still loads)
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now()
);
-- Upgrading a project that was created before stores existed: add the column, move every product into the
-- first store, then require it. Safe to run again.
alter table products add column if not exists store_id bigint references stores (id) on delete cascade;
update products set store_id = (select min(id) from stores) where store_id is null;
alter table products alter column store_id set not null;
-- Units already ordered from the supplier but not yet received. Safe to run again.
alter table products add column if not exists on_order_units numeric not null default 0 check (on_order_units >= 0);
-- product names are unique inside a store, ignoring upper/lower case (the same name may exist in two stores)
drop index if exists products_name_unique;
create unique index if not exists products_store_name_unique on products (store_id, lower(name));

-- 2. Sales records ----------------------------------------------------------
create table if not exists sales_records (
    id             bigint generated always as identity primary key,
    product_id     bigint  not null references products (id) on delete cascade,
    sale_date      date    not null,
    quantity_sold  numeric not null check (quantity_sold > 0)
);
create index if not exists sales_product_date on sales_records (product_id, sale_date);

-- 3. Inventory (stock) records ----------------------------------------------
-- End-of-day stock for a product on a date. One record per product per day.
create table if not exists inventory_records (
    id              bigint generated always as identity primary key,
    product_id      bigint  not null references products (id) on delete cascade,
    record_date     date    not null,
    stock_quantity  numeric not null check (stock_quantity >= 0),
    unique (product_id, record_date)
);

-- 4. Settings, one row per store ---------------------------------------------
create table if not exists store_settings (
    store_id               bigint primary key references stores (id) on delete cascade,
    sales_period_days      integer not null check (sales_period_days >= 1),
    buffer_days            integer not null check (buffer_days >= 0),
    max_days_of_supply     integer not null check (max_days_of_supply >= 1),
    target_days_of_supply  integer not null check (target_days_of_supply >= 1),
    updated_at             timestamptz not null default now(),
    check (target_days_of_supply <= max_days_of_supply)
);
create table if not exists user_settings (
    id                     integer primary key check (id = 1),
    sales_period_days      integer not null check (sales_period_days >= 1),
    buffer_days            integer not null check (buffer_days >= 0),
    max_days_of_supply     integer not null check (max_days_of_supply >= 1),
    target_days_of_supply  integer not null check (target_days_of_supply >= 1),
    updated_at             timestamptz not null default now(),
    check (target_days_of_supply <= max_days_of_supply)
);
-- Older projects: copy the single settings row into the first store (only if it has none yet)
insert into store_settings (store_id, sales_period_days, buffer_days, max_days_of_supply, target_days_of_supply)
    select (select min(id) from stores), sales_period_days, buffer_days, max_days_of_supply, target_days_of_supply
    from user_settings where id = 1
    and not exists (select 1 from store_settings);
-- (the old one-row table is kept only so this copy can run; nothing reads it any more)


-- 5. Alerts (one active alert per product) ----------------------------------
create table if not exists alerts (
    id                bigint generated always as identity primary key,
    product_id        bigint not null unique references products (id) on delete cascade,
    classification    text   not null check (classification in
                        ('Stockout risk', 'Understock risk', 'Overstock risk', 'No recent sales')),
    explanation       text   not null,
    suggested_action  text   not null,
    reviewed          boolean not null default false,
    reviewed_at       timestamptz,
    created_at        timestamptz not null default now()
);

-- 6. Price records ----------------------------------------------------------
-- The Price Market page (balanse/price_market.py): supplier prices and market prices for reference.
-- A project made before the Price Market was built: run sql/price_market.sql once instead.
create table if not exists price_records (
    id                  bigint generated always as identity primary key,
    product_id          bigint references products (id) on delete cascade,
    market_or_supplier  text,
    recorded_price      numeric,
    price_unit          text,
    date_recorded       date,
    data_source         text,
    price_kind          text not null default 'supplier' check (price_kind in ('supplier', 'market')),
    units_per_price_unit numeric not null default 1 check (units_per_price_unit > 0),
    note                text,
    created_at          timestamptz default now()
);

-- 7. Accounts: businesses and their members ---------------------------------
-- Every person signs in with Supabase Auth (email and password). A person belongs to one business,
-- as its owner or as staff. Stores belong to a business, and everything else belongs to a store, so
-- the rules below let each person reach only their own business's data.
create table if not exists businesses (
    id          bigint generated always as identity primary key,
    name        text        not null check (length(trim(name)) between 1 and 80),
    join_code   text        not null unique default upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12)),
    created_at  timestamptz not null default now()
);
create table if not exists members (
    user_id       uuid        primary key references auth.users (id) on delete cascade,
    business_id   bigint      not null references businesses (id) on delete cascade,
    role          text        not null check (role in ('owner', 'staff')),
    display_name  text        not null default '',
    email         text        not null default '',
    created_at    timestamptz not null default now()
);
create index if not exists members_business on members (business_id);
-- New join codes are 12 characters (48 random bits). Older 8-character codes keep working until replaced.
-- (create table above does not change a table that already exists, so the default is set here too)
alter table businesses alter column join_code set default upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12));

-- Wrong join codes typed by each signed-in person, so guessing codes can be slowed down.
-- Row Level Security is on and there are no policies: only the functions below (security definer) touch it.
create table if not exists join_attempts (
    id       bigint generated always as identity primary key,
    user_id  uuid        not null,
    at       timestamptz not null default now()
);
create index if not exists join_attempts_user_at on join_attempts (user_id, at);
alter table join_attempts enable row level security;
revoke all on join_attempts from anon, authenticated;
-- Stores now belong to a business (added before the helper functions below, which refer to it)
alter table stores add column if not exists business_id bigint references businesses (id) on delete cascade;

-- Helpers used by the rules. "security definer" lets them read members without the rules looping.
create or replace function public.my_business() returns bigint
    language sql stable security definer set search_path = public
    as $$ select business_id from members where user_id = auth.uid() $$;
create or replace function public.is_owner() returns boolean
    language sql stable security definer set search_path = public
    as $$ select coalesce((select role = 'owner' from members where user_id = auth.uid()), false) $$;
create or replace function public.my_store(sid bigint) returns boolean
    language sql stable security definer set search_path = public
    as $$ select exists (select 1 from stores where id = sid and business_id = public.my_business()) $$;
create or replace function public.my_product(pid bigint) returns boolean
    language sql stable security definer set search_path = public
    as $$ select exists (select 1 from products p join stores s on s.id = p.store_id
                         where p.id = pid and s.business_id = public.my_business()) $$;

-- New stores take the signed-in person's business automatically.
alter table stores alter column business_id set default public.my_business();
drop index if exists stores_name_unique;                       -- store names only need to be unique inside one business
create unique index if not exists stores_business_name_unique on stores (business_id, lower(name));
-- the "Main store" row created above for single-user projects has no business; remove it while it is empty
delete from stores where business_id is null and not exists (select 1 from products where products.store_id = stores.id);

-- Signing up as an owner: creates the business, the owner's membership and the first store.
create or replace function public.create_business(business_name text, display_name text default '')
    returns json language plpgsql security definer set search_path = public as $$
declare biz businesses;
begin
    if auth.uid() is null then raise exception 'Sign in first.'; end if;
    if exists (select 1 from members where user_id = auth.uid()) then raise exception 'This account already belongs to a business.'; end if;
    if length(trim(coalesce(business_name, ''))) = 0 then raise exception 'Enter the business name.'; end if;
    insert into businesses (name) values (trim(business_name)) returning * into biz;
    insert into members (user_id, business_id, role, display_name, email)
        values (auth.uid(), biz.id, 'owner', coalesce(trim(display_name), ''), coalesce(auth.jwt() ->> 'email', ''));
    insert into stores (name, business_id) values ('Main store', biz.id);
    return json_build_object('business_id', biz.id, 'business_name', biz.name, 'role', 'owner');
end $$;

-- Signing up as staff: joins the business whose join code was typed.
create or replace function public.join_business(code text, display_name text default '')
    returns json language plpgsql security definer set search_path = public as $$
declare biz businesses;
begin
    if auth.uid() is null then raise exception 'Sign in first.'; end if;
    if exists (select 1 from members where user_id = auth.uid()) then raise exception 'This account already belongs to a business.'; end if;
    delete from join_attempts where at < now() - interval '1 day';
    if (select count(*) from join_attempts where user_id = auth.uid() and at > now() - interval '1 hour') >= 10 then
        raise exception 'Too many wrong join codes. Wait an hour, or ask the owner to check the code.';
    end if;
    select * into biz from businesses where join_code = upper(trim(code));
    if biz.id is null then
        -- A wrong code is recorded and then ANSWERED (not raised): raising would undo the record.
        insert into join_attempts (user_id) values (auth.uid());
        return json_build_object('error', 'That join code is not right. Ask the owner for the current code.');
    end if;
    delete from join_attempts where user_id = auth.uid();
    insert into members (user_id, business_id, role, display_name, email)
        values (auth.uid(), biz.id, 'staff', coalesce(trim(display_name), ''), coalesce(auth.jwt() ->> 'email', ''));
    return json_build_object('business_id', biz.id, 'business_name', biz.name, 'role', 'staff');
end $$;

-- Who am I: the signed-in person's business and role (null until they have finished signing up).
create or replace function public.my_membership() returns json
    language sql stable security definer set search_path = public as $$
    select json_build_object('business_id', b.id, 'business_name', b.name, 'role', m.role,
                             'display_name', m.display_name, 'email', m.email,
                             'join_code', case when m.role = 'owner' then b.join_code end)
    from members m join businesses b on b.id = m.business_id where m.user_id = auth.uid() $$;

-- Owner only: a new join code (the old one stops working), and removing a staff member.
create or replace function public.new_join_code() returns text
    language plpgsql security definer set search_path = public as $$
declare code text;
begin
    if not public.is_owner() then raise exception 'Only the owner can change the join code.'; end if;
    code := upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12));
    update businesses set join_code = code where id = public.my_business();
    return code;
end $$;
create or replace function public.remove_member(member uuid) returns void
    language plpgsql security definer set search_path = public as $$
begin
    if not public.is_owner() then raise exception 'Only the owner can remove people.'; end if;
    if member = auth.uid() then raise exception 'The owner cannot remove their own account.'; end if;
    delete from members where user_id = member and business_id = public.my_business() and role = 'staff';
    -- the removed person may still know the code, so it is replaced
    update businesses set join_code = upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12))
        where id = public.my_business();
end $$;

-- Security ------------------------------------------------------------------
-- The app connects with the public "anon" key and the signed-in person's session, never the
-- service_role key. Row Level Security is on for every table; the policies below decide what a
-- signed-in person may read or change. Owners can do everything in their business. Staff can do
-- the day-to-day work but cannot change the settings, add, rename or delete stores, delete products
-- or remove sales records.
alter table businesses        enable row level security;
alter table members           enable row level security;
alter table stores            enable row level security;
alter table store_settings    enable row level security;
alter table products          enable row level security;
alter table sales_records     enable row level security;
alter table inventory_records enable row level security;
alter table user_settings     enable row level security;
alter table alerts            enable row level security;
alter table price_records     enable row level security;

-- (each policy is dropped first so this file can be run again)
drop policy if exists "business: members read"       on businesses;
drop policy if exists "business: owner renames"      on businesses;
drop policy if exists "members: same business reads" on members;
drop policy if exists "stores: members read"         on stores;
drop policy if exists "stores: owner adds"           on stores;
drop policy if exists "stores: owner renames"        on stores;
drop policy if exists "stores: owner deletes"        on stores;
drop policy if exists "settings: members read"       on store_settings;
drop policy if exists "settings: owner adds"         on store_settings;
drop policy if exists "settings: owner changes"      on store_settings;
drop policy if exists "products: members read"       on products;
drop policy if exists "products: members add"        on products;
drop policy if exists "products: members edit"       on products;
drop policy if exists "products: owner deletes"      on products;
drop policy if exists "sales: members read"          on sales_records;
drop policy if exists "sales: members add"           on sales_records;
drop policy if exists "sales: owner deletes"         on sales_records;
drop policy if exists "stock: members read"          on inventory_records;
drop policy if exists "stock: members add"           on inventory_records;
drop policy if exists "stock: members edit"          on inventory_records;
drop policy if exists "stock: owner deletes"         on inventory_records;
drop policy if exists "alerts: members manage"       on alerts;
drop policy if exists "prices: members read"         on price_records;
drop policy if exists "prices: members add"          on price_records;
drop policy if exists "prices: owner deletes"        on price_records;

create policy "business: members read"       on businesses for select to authenticated using (id = public.my_business());
create policy "business: owner renames"      on businesses for update to authenticated using (id = public.my_business() and public.is_owner());
create policy "members: same business reads" on members    for select to authenticated using (business_id = public.my_business());

create policy "stores: members read"   on stores for select to authenticated using (business_id = public.my_business());
create policy "stores: owner adds"     on stores for insert to authenticated with check (business_id = public.my_business() and public.is_owner());
create policy "stores: owner renames"  on stores for update to authenticated using (business_id = public.my_business() and public.is_owner());
create policy "stores: owner deletes"  on stores for delete to authenticated using (business_id = public.my_business() and public.is_owner());

create policy "settings: members read"   on store_settings for select to authenticated using (public.my_store(store_id));
create policy "settings: owner adds"     on store_settings for insert to authenticated with check (public.my_store(store_id) and public.is_owner());
create policy "settings: owner changes"  on store_settings for update to authenticated using (public.my_store(store_id) and public.is_owner());

create policy "products: members read"   on products for select to authenticated using (public.my_store(store_id));
create policy "products: members add"    on products for insert to authenticated with check (public.my_store(store_id));
create policy "products: members edit"   on products for update to authenticated using (public.my_store(store_id)) with check (public.my_store(store_id));
create policy "products: owner deletes"  on products for delete to authenticated using (public.my_store(store_id) and public.is_owner());

create policy "sales: members read"      on sales_records for select to authenticated using (public.my_product(product_id));
create policy "sales: members add"       on sales_records for insert to authenticated with check (public.my_product(product_id));
create policy "sales: owner deletes"     on sales_records for delete to authenticated using (public.my_product(product_id) and public.is_owner());

create policy "stock: members read"      on inventory_records for select to authenticated using (public.my_product(product_id));
create policy "stock: members add"       on inventory_records for insert to authenticated with check (public.my_product(product_id));
create policy "stock: members edit"      on inventory_records for update to authenticated using (public.my_product(product_id)) with check (public.my_product(product_id));
create policy "stock: owner deletes"     on inventory_records for delete to authenticated using (public.my_product(product_id) and public.is_owner());

-- alerts are kept in step automatically whenever anyone opens the app, so every member may write them
create policy "alerts: members manage"   on alerts for all to authenticated using (public.my_product(product_id)) with check (public.my_product(product_id));
create policy "prices: members read"     on price_records for select to authenticated using (public.my_product(product_id));
create policy "prices: members add"      on price_records for insert to authenticated with check (public.my_product(product_id));
create policy "prices: owner deletes"    on price_records for delete to authenticated using (public.my_product(product_id) and public.is_owner());
-- user_settings (from single-user versions) gets no policy: nothing reads it any more.

-- Table access for signed-in people ----------------------------------------
-- Newer Supabase projects do not give the API roles access to new tables automatically, so it is
-- granted here. Signed-in people ("authenticated") may use the tables; the row-level policies above
-- then decide WHICH rows. People who are not signed in ("anon") get nothing.
grant usage on schema public to authenticated;
grant select, insert, update, delete on table
    businesses, members, stores, store_settings, products, sales_records, inventory_records, alerts, price_records
    to authenticated;
grant usage, select on all sequences in schema public to authenticated;     -- new ids for inserted rows
revoke all on table
    businesses, members, stores, store_settings, products, sales_records, inventory_records, alerts, price_records, user_settings
    from anon;

-- The account functions are for signed-in people only
revoke all on function public.create_business(text, text), public.join_business(text, text), public.my_membership(),
                       public.new_join_code(), public.remove_member(uuid) from public, anon;
grant execute on function public.create_business(text, text), public.join_business(text, text), public.my_membership(),
                          public.new_join_code(), public.remove_member(uuid) to authenticated;
