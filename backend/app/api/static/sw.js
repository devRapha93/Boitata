// Service worker do Boitatá: só recebe e mostra notificações. Não guarda páginas em cache,
// para o mapa nunca mostrar dados velhos como se fossem atuais.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { corpo: e.data && e.data.text() }; }
  const titulo = d.titulo || "Boitatá";
  e.waitUntil(self.registration.showNotification(titulo, {
    body: d.corpo || "",
    icon: "/icone-192.png",
    badge: "/selo-96.png",
    tag: d.tag || undefined,
    renotify: Boolean(d.tag),
    requireInteraction: d.prioridade === "alta",
    data: { url: d.url || "/" },
    lang: "pt-BR",
  }));
});

self.addEventListener("notificationclick", e => {
  e.notification.close();
  const alvo = new URL(e.notification.data?.url || "/", self.location.origin).href;
  e.waitUntil((async () => {
    const abertas = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of abertas) {
      if (new URL(c.url).origin === self.location.origin && "navigate" in c) {
        await c.focus();
        return c.navigate(alvo);
      }
    }
    return self.clients.openWindow(alvo);
  })());
});

// O navegador pode trocar a inscrição sozinho (chave vencida); avisa o servidor.
self.addEventListener("pushsubscriptionchange", e => {
  e.waitUntil((async () => {
    const antiga = e.oldSubscription;
    const nova = e.newSubscription || await self.registration.pushManager.subscribe(antiga.options);
    const r = await fetch("/api/v1/push/inscricoes/consultar", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ endpoint: antiga.endpoint }) });
    const atual = await r.json();
    if (!atual.inscrito) return;
    await fetch("/api/v1/push/inscricoes", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ inscricao: nova.toJSON(), preferencias: atual.preferencias }) });
    await fetch("/api/v1/push/inscricoes/cancelar", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ endpoint: antiga.endpoint }) });
  })());
});
