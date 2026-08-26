-- EasyClean · migración: PIN de acceso al portal ahora es por Cliente (no por subcliente)
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.client_groups add column if not exists pin text;
