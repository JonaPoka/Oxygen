// Runs the probe in a dedicated, shared or service worker. The message holds the
// fonts to look for, and the port to answer on.
importScripts("/probe.js");

function answer(event) {
  const result = probe(event.data)
      .catch(error => ({error: String(error.stack ?? error)}))
      .then(values => event.ports[0].postMessage(values));
  event.waitUntil?.(result);
}

self.onmessage = answer;
self.onconnect = event => { event.ports[0].onmessage = answer; };
