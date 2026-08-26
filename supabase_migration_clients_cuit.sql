-- Lavadero Norte · migración: datos fiscales del subcliente (para emitir Factura A por AFIP
-- desde el portal de cada Cliente a sus propios subclientes)
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.clients add column if not exists cuit text;
alter table public.clients add column if not exists razon_social text;
alter table public.clients add column if not exists condicion_iva text;
