-- EasyClean · esquema de base de datos para Supabase
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" (menú izquierdo) →
-- "New query" → pegá todo este archivo → botón "Run".

create table if not exists public.meta (
  id int primary key default 1,
  admin_pin text not null default '1234',
  next_remito_number int not null default 1001,
  constraint meta_singleton check (id = 1)
);

create table if not exists public.drivers (
  id text primary key,
  name text not null,
  pin text not null
);

create table if not exists public.clients (
  id text primary key,
  name text not null,
  type text not null,
  address text,
  contact text,
  active boolean not null default true
);

create table if not exists public.products (
  id text primary key,
  category text not null,
  type text not null,
  size text,
  sku text,
  unit_price_per_day numeric not null default 0,
  total_stock numeric not null default 0,
  stock_lavadero numeric not null default 0
);

create table if not exists public.client_stock (
  client_id text not null references public.clients(id) on delete cascade,
  product_id text not null references public.products(id) on delete cascade,
  qty numeric not null default 0,
  primary key (client_id, product_id)
);

create table if not exists public.movements (
  id text primary key,
  type text not null,                 -- 'compra' | 'entrega_retiro'
  date date not null,
  timestamp timestamptz not null,
  product_id text,                    -- usado en compras
  qty numeric,                        -- usado en compras
  note text,
  client_id text references public.clients(id) on delete set null,
  driver_id text references public.drivers(id) on delete set null,
  items jsonb,                        -- usado en entregas/retiros: [{productId, delivered, picked}]
  signature_type text,
  signature_data text,
  remito_number int
);

create index if not exists movements_date_idx on public.movements(date);
create index if not exists movements_client_idx on public.movements(client_id);

-- Habilita la lectura/escritura en tiempo real para que el dashboard se actualice solo.
alter publication supabase_realtime add table public.movements;
alter publication supabase_realtime add table public.products;
alter publication supabase_realtime add table public.client_stock;
alter publication supabase_realtime add table public.clients;
alter publication supabase_realtime add table public.drivers;

-- Seguridad: la app usa PIN propio (no Supabase Auth), así que habilitamos acceso abierto
-- con la clave pública (anon). Esto es equivalente al nivel de seguridad actual de la app
-- (cualquiera con el link puede operarla). Si más adelante querés restringirlo con login
-- real, avisame y lo ajustamos con Supabase Auth + políticas por usuario.
alter table public.meta enable row level security;
alter table public.drivers enable row level security;
alter table public.clients enable row level security;
alter table public.products enable row level security;
alter table public.client_stock enable row level security;
alter table public.movements enable row level security;

create policy "anon full access" on public.meta for all using (true) with check (true);
create policy "anon full access" on public.drivers for all using (true) with check (true);
create policy "anon full access" on public.clients for all using (true) with check (true);
create policy "anon full access" on public.products for all using (true) with check (true);
create policy "anon full access" on public.client_stock for all using (true) with check (true);
create policy "anon full access" on public.movements for all using (true) with check (true);
