self.onactivate = event => event.waitUntil(clients.claim());

// Reports the URL that the page and the worker see.
self.onfetch = event => {
  if (new URL(event.request.url).pathname !== "/app")
    return;
  event.respondWith(new Response(`<!doctype html>
      <script src="/report.js"></script>
      <script>report({url: location.href,
                      worker: ${JSON.stringify(event.request.url)}});</script>`,
      {headers: {"Content-Type": "text/html"}}));
};
