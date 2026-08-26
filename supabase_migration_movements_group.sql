-- EasyClean · migración: Cliente asociado a una compra de stock
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.movements add column if not exists group_id text references public.client_groups(id) on delete set null;
