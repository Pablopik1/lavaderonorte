-- Lavadero Norte · migración: Total Facturado editable (con descuento) por cliente y período
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

create table if not exists public.billing_records (
  id text primary key,
  client_id text not null references public.clients(id) on delete cascade,
  period_from date not null,
  period_to date not null,
  discount_percent numeric not null default 0,
  total_facturado numeric not null default 0,
  updated_at timestamptz default now()
);

alter table public.billing_records enable row level security;
create policy "anon full access" on public.billing_records for all using (true) with check (true);

alter publication supabase_realtime add table public.billing_records;
