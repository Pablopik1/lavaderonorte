-- Lavadero Norte · migración combinada: datos fiscales para Factura AFIP
-- (subclientes + Clientes). Corré esto una sola vez en el SQL Editor de Supabase.

-- Subclientes (clients)
alter table public.clients add column if not exists cuit text;
alter table public.clients add column if not exists razon_social text;
alter table public.clients add column if not exists condicion_iva text;

-- Clientes (client_groups)
alter table public.client_groups add column if not exists condicion_iva text;
