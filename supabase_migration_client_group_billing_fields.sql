-- Lavadero Norte · migración: datos de facturación estructurados por Cliente
-- (Razón social, Dirección, CUIT, Tipo de factura), se muestran en el PDF de facturación.
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.client_groups add column if not exists billing_razon_social text;
alter table public.client_groups add column if not exists billing_direccion text;
alter table public.client_groups add column if not exists billing_cuit text;
alter table public.client_groups add column if not exists billing_tipo_factura text;
