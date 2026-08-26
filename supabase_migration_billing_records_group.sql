-- Lavadero Norte · migración: Total Facturado editable (con descuento) también a nivel Cliente
-- (además del ya existente a nivel subcliente). Permite que billing_records guarde un registro
-- por Cliente (group_id) además de por subcliente (client_id).
-- Cómo correrlo: en tu proyecto de Supabase, andá a "SQL Editor" → "New query" →
-- pegá todo este archivo → botón "Run". Solo hace falta correrlo una vez.

alter table public.billing_records alter column client_id drop not null;
alter table public.billing_records add column if not exists group_id text references public.client_groups(id) on delete cascade;
