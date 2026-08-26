-- EasyClean · migración: clientes con subclientes
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

create table if not exists public.client_groups (
  id text primary key,
  name text not null
);

alter table public.client_groups enable row level security;
create policy "anon full access" on public.client_groups for all using (true) with check (true);

alter publication supabase_realtime add table public.client_groups;

alter table public.clients add column if not exists group_id text references public.client_groups(id);
