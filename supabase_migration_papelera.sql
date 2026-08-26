-- EasyClean · migración: papelera de reciclaje (soft delete)
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.clients   add column if not exists deleted_at timestamptz;
alter table public.products  add column if not exists deleted_at timestamptz;
alter table public.drivers   add column if not exists deleted_at timestamptz;
alter table public.movements add column if not exists deleted_at timestamptz;

create index if not exists clients_deleted_at_idx   on public.clients(deleted_at);
create index if not exists products_deleted_at_idx  on public.products(deleted_at);
create index if not exists drivers_deleted_at_idx   on public.drivers(deleted_at);
create index if not exists movements_deleted_at_idx on public.movements(deleted_at);
