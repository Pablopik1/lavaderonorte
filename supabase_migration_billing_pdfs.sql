-- Guardado de PDFs de facturación + datos de la factura AFIP en el historial.
-- Ejecutar una vez en Supabase → SQL Editor.

alter table billing_records add column if not exists pdf_path text;
alter table billing_records add column if not exists afip_numero text;
alter table billing_records add column if not exists afip_cae text;
alter table billing_records add column if not exists afip_pdf_path text;

-- Bucket privado para los PDFs
insert into storage.buckets (id, name, public)
values ('facturas', 'facturas', false)
on conflict (id) do nothing;

-- Mismo modelo de acceso "anon full access" que el resto de la app.
drop policy if exists "anon full access facturas" on storage.objects;
create policy "anon full access facturas" on storage.objects
  for all to anon, authenticated
  using (bucket_id = 'facturas') with check (bucket_id = 'facturas');
