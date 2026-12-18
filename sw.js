// EasyClean · Service Worker
// Cachea el "cascarón" de la app para que abra rápido y funcione (modo lectura de lo último
// visto) aunque el chofer se quede sin señal un momento. Los datos siguen viviendo en Supabase:
// esto solo cachea los archivos estáticos, no reemplaza la conexión a internet para sincronizar.

const CACHE_NAME = 'easyclean-v6';
const APP_SHELL = [
  './gestion-textil.html',
  './lightversion@2x.png',
  './darkversion@2x.png',
  './manifest.json',
  './logo-remito.png',
  './favicon.ico',
  './favicon-32.png',
  './apple-touch-icon.png',
  './icon-192.png',
  './icon-512.png',
  './lavadero_icono.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  // Red primero (para tener siempre la versión más nueva del archivo), con respaldo en caché
  // si no hay conexión.
  event.respondWith(
    fetch(event.request)
      .then((res) => {
        const resClone = res.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(event.request, resClone));
        return res;
      })
      .catch(() => caches.match(event.request))
  );
});
