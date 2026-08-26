-- Lavadero Norte · migración: datos de facturación (fiscales/bancarios) por Cliente,
-- se muestran en el PDF de facturación.
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.client_groups add column if not exists billing_info text;
