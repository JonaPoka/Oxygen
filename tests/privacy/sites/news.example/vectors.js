// Each vector requests its own subdomain of a tracker (||hotjar.com^$third-party
// in EasyPrivacy), so the server log shows which ones got through.
const tracker = name => `https://${name}.hotjar.com/oxygen-test`;
const viaRedirect = name => `/redirect?to=${encodeURIComponent(tracker(name))}`;

// Resolves once the element has loaded or failed.
function settled(element, parent = document.body) {
  return new Promise(resolve => {
    element.onload = element.onerror = resolve;
    parent.append(element);
  });
}

function element(tag, attributes) {
  return Object.assign(document.createElement(tag), attributes);
}

function message(target) {
  return new Promise(resolve => {
    target.onmessage = resolve;
    target.onerror = resolve;
  });
}

const noCors = {mode: "no-cors"};

const vectors = {
  script: () => settled(element("script", {src: tracker("script")})),
  stylesheet: () => settled(
      element("link", {rel: "stylesheet", href: tracker("stylesheet")})),
  image: () => settled(element("img", {src: tracker("image")})),
  iframe: () => settled(element("iframe", {src: tracker("iframe")})),
  fetch: () => fetch(tracker("fetch"), noCors),
  "fetch-keepalive": () =>
      fetch(tracker("fetch-keepalive"), {...noCors, keepalive: true}),
  xhr: () => new Promise(resolve => {
    const xhr = new XMLHttpRequest();
    xhr.onloadend = resolve;
    xhr.open("GET", tracker("xhr"));
    xhr.send();
  }),
  beacon: () => navigator.sendBeacon(tracker("beacon"), "x"),
  prefetch: () => settled(
      element("link", {rel: "prefetch", href: tracker("prefetch")})),
  websocket: () => new Promise(resolve => {
    const socket = new WebSocket(tracker("websocket").replace("https", "wss"));
    socket.onopen = () => socket.close();
    socket.onclose = resolve;
  }),

  // A first-party URL that redirects to the tracker.
  "redirect-script": () =>
      settled(element("script", {src: viaRedirect("redirect-script")})),
  "redirect-image": () =>
      settled(element("img", {src: viaRedirect("redirect-image")})),
  "redirect-iframe": () =>
      settled(element("iframe", {src: viaRedirect("redirect-iframe")})),
  "redirect-fetch": () => fetch(viaRedirect("redirect-fetch"), noCors),

  // worker.js makes its own requests, named after the worker.
  worker: () => message(new Worker("/worker.js", {name: "worker"})),
  "blob-worker": () => {
    const source = `importScripts("${location.origin}/worker.js")`;
    const url = URL.createObjectURL(new Blob([source]));
    return message(new Worker(url, {name: "blob-worker"}));
  },
  "shared-worker": () => {
    const worker = new SharedWorker("/worker.js", {name: "shared-worker"});
    return message(worker.port);
  },
  "service-worker": async () => {
    await navigator.serviceWorker.register("/service_worker.js");
    const {active} = await navigator.serviceWorker.ready;
    const channel = new MessageChannel();
    active.postMessage("go", [channel.port2]);
    await message(channel.port1);
  },

  // Frames: another site's, and the two kinds that inherit this page's origin.
  "embedded-frame": async () => {
    const done = message(window);
    await settled(element("iframe", {src: "https://embed.example/frame.html"}));
    await done;
  },
  "srcdoc-frame": () => settled(element(
      "iframe", {srcdoc: `<img src="${tracker("srcdoc-frame")}">`})),
  "blank-frame": () => {
    const frame = element("iframe", {});
    document.body.append(frame);
    return frame.contentWindow.fetch(tracker("blank-frame"), noCors);
  },
};

addEventListener("DOMContentLoaded", async () => {
  const timeout = new Promise(resolve => setTimeout(resolve, 15000, "timeout"));
  const outcomes = {};
  await Promise.all(Object.entries(vectors).map(async ([name, run]) => {
    try {
      const result = await Promise.race([run(), timeout]);
      outcomes[name] = result === "timeout" ? "timeout" : "settled";
    } catch (error) {
      outcomes[name] = String(error);
    }
  }));
  report(outcomes);
});
