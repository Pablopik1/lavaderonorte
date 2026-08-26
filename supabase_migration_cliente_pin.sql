-- EasyClean · migración: acceso de cliente (portal de solo lectura)
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.clients add column if not exists pin text;
