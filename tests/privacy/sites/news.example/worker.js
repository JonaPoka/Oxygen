// Contacts the tracker from a dedicated, blob or shared worker, then says so.
const tracker = kind => `https://${self.name}-${kind}.hotjar.com/oxygen-test`;

async function run() {
  await fetch(tracker("fetch"), {mode: "no-cors"}).catch(() => {});
  try {
    importScripts(tracker("import"));
  } catch {
    // Blocked, or not a script.
  }
  await new Promise(resolve => {
    const socket = new WebSocket(tracker("websocket").replace("https", "wss"));
    socket.onopen = () => socket.close();
    socket.onclose = resolve;
  });
}

if (self.SharedWorkerGlobalScope) {
  self.onconnect = event => run().then(() => event.ports[0].postMessage("done"));
} else {
  run().then(() => self.postMessage("done"));
}
