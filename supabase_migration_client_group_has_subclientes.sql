-- Lavadero Norte · migración: marcar si un Cliente tiene subclientes o entrega directa
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.client_groups add column if not exists has_subclientes boolean not null default true;
