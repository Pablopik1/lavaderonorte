-- Lavadero Norte · migración: condición frente al IVA del Cliente (para Factura A por AFIP)
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.client_groups add column if not exists condicion_iva text;
