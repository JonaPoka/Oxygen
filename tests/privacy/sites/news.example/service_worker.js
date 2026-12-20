self.onmessage = event => event.waitUntil(
    fetch("https://service-worker.hotjar.com/oxygen-test", {mode: "no-cors"})
        .catch(() => {})
        .then(() => event.ports[0].postMessage("done")));
