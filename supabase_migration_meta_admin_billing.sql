-- Lavadero Norte · migración: datos de facturación propios del administrador
-- (distintos de los datos de facturación de cada Cliente, que ya viven en client_groups)
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.meta add column if not exists billing_razon_social text;
alter table public.meta add column if not exists billing_direccion text;
alter table public.meta add column if not exists billing_cuit text;
alter table public.meta add column if not exists billing_tipo_factura text;
