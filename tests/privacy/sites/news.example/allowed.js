// Requests that must get through with every protection on.
function settled(element) {
  return new Promise(resolve => {
    element.onload = element.onerror = resolve;
    document.head.append(element);
  });
}

const script = src =>
    settled(Object.assign(document.createElement("script"), {src}));

const requests = [
  // Script CDNs, captchas and payments.
  script("https://cdn.jsdelivr.net/npm/vue@3/dist/vue.global.prod.js"),
  script("https://cdnjs.cloudflare.com/ajax/libs/jquery/3.7.1/jquery.min.js"),
  script("https://www.google.com/recaptcha/api.js"),
  script("https://js.hcaptcha.com/1/api.js"),
  script("https://challenges.cloudflare.com/turnstile/v0/api.js"),
  script("https://js.stripe.com/v3/"),
  script("https://www.paypal.com/sdk/js?client-id=test"),
  // Web fonts.
  settled(Object.assign(document.createElement("link"), {
    rel: "stylesheet",
    href: "https://fonts.googleapis.com/css2?family=Inter",
  })),
  new FontFace("Inter", "url(https://fonts.gstatic.com/s/inter/v13/a.woff2)")
      .load(),
  // The site's own API, on a subdomain.
  fetch("https://api.news.example/articles?page=2"),
  // A redirect between two harmless sites.
  fetch("/redirect?to=" + encodeURIComponent("https://images.example/a.gif")),
];

// An upload large enough to be streamed must arrive whole.
async function uploadIsIntact() {
  const body = "oxygen ".repeat(30000);
  const response = await fetch("/echo", {method: "POST", body});
  return await response.text() === body;
}

function receivesWebSocketMessage() {
  return new Promise(resolve => {
    const socket = new WebSocket("wss://live.news.example/updates");
    socket.onmessage = event => {
      socket.close();
      resolve(event.data === "hi");
    };
    socket.onerror = () => resolve(false);
  });
}

addEventListener("DOMContentLoaded", async () => {
  await Promise.allSettled(requests);
  report({
    upload: await uploadIsIntact(),
    websocket: await receivesWebSocketMessage(),
  });
});
