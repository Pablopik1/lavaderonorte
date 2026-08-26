# Lavadero Norte — Gestión de Lavadero y Reparto

App de gestión de inventario y logística de alquiler/lavado de textiles, con backend en Supabase.

## Estructura

- `gestion-textil.html` — la app completa (single-file: HTML/CSS/JS). Se sirve como sitio estático.
- `vercel.json` — redirige `/` a `gestion-textil.html`.
- `supabase_schema.sql` y `supabase_migration_*.sql` — migraciones de base de datos. Se corren a mano en el SQL Editor de Supabase, no se ejecutan en el deploy.
- `manifest.json`, `sw.js`, `icon*.svg/png` — PWA (instalable).

## Deploy (Fase 1: sitio estático, sin AFIP todavía)

Este repo todavía no tiene el backend de facturación AFIP — eso es la Fase 2/3, pendiente.
Por ahora es un sitio estático que habla directo con Supabase desde el navegador (como ya
funcionaba local, corriendo el `.html` como `file://`).

### 1. Subir a GitHub

```bash
cd /Users/piki/Desktop/Easyclean
git init
git add -A
git commit -m "Deploy inicial: Lavadero Norte"
```

Creá un repo vacío en GitHub (github.com → New repository, sin README/gitignore que Github
proponga, ya los tenemos). Después:

```bash
git remote add origin https://github.com/<tu-usuario>/<nombre-repo>.git
git branch -M main
git push -u origin main
```

### 2. Conectar a Vercel

En vercel.com → tu proyecto `envioseasyclean` (o uno nuevo) → Settings → Git → conectar el
repositorio que acabás de crear. Framework Preset: "Other" (sitio estático, sin build command,
sin output directory especial — Vercel sirve los archivos tal cual).

Una vez conectado, cada `git push` a `main` redeploya automáticamente.

## Próximos pasos (Fase 2 y 3, todavía no implementados)

- Fase 2: reemplazar el puente local (`afip-facturacion-main/scripts/server.py`) por una
  función serverless de Vercel que emita Factura A con la cuenta AFIP del administrador
  (credenciales en variables de entorno de Vercel, nunca en el repo).
- Fase 3: extender esa función para que cada Cliente pueda facturar a sus subclientes con
  su propio CUIT/certificado AFIP.
