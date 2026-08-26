-- EasyClean · migración: cada producto pertenece a un Cliente
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.products add column if not exists group_id text references public.client_groups(id) on delete set null;
