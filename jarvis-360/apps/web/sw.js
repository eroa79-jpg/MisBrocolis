// Solo cachea el shell estático; las llamadas /api nunca se cachean (datos confidenciales).
const C="jarvis-shell-v1",F=["/","/manifest.json","/icon.svg"];
self.addEventListener("install",e=>e.waitUntil(caches.open(C).then(c=>c.addAll(F))));
self.addEventListener("fetch",e=>{const u=new URL(e.request.url);if(u.pathname.startsWith("/api")||e.request.method!=="GET")return;
 e.respondWith(fetch(e.request).catch(()=>caches.match(e.request)))});
