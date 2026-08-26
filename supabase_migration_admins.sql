-- EasyClean · migración: múltiples usuarios administradores
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

create table if not exists public.admins (
  id text primary key,
  name text not null,
  pin text not null
);

alter table public.admins enable row level security;
create policy "anon full access" on public.admins for all using (true) with check (true);

alter publication supabase_realtime add table public.admins;
