-- Lavadero Norte · migración: entrega directa al Cliente (sin subcliente)
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.clients add column if not exists is_direct boolean not null default false;
