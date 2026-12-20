// Finds out what this site stored before, then stores all of it (again). Runs on
// the top-level page and in a third-party frame, where the browser keeps a separate
// copy for each top-level site.
const NAME = "oxygen-test";
const isEmbedded = window !== top;

async function find() {
  return {
    cookie: document.cookie.split("; ").includes(`${NAME}=1`),
    localStorage: localStorage.getItem(NAME) === "1",
    indexedDB: (await indexedDB.databases()).some(db => db.name === NAME),
    cacheStorage: await caches.has(NAME),
    // Not getRegistration(): it would also find the probe's worker for the whole site.
    serviceWorker: (await navigator.serviceWorker.getRegistrations())
        .some(registration => registration.scope.endsWith("/storage/")),
  };
}

function openDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(NAME);
    request.onupgradeneeded = () => request.result.createObjectStore("values");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function store() {
  // Third parties only get cookies of their own for each top-level site.
  document.cookie = `${NAME}=1; max-age=86400; Secure; SameSite=None` +
      (isEmbedded ? "; Partitioned" : "");
  localStorage.setItem(NAME, "1");
  (await openDatabase()).close();
  await (await caches.open(NAME)).put("/storage/entry", new Response("1"));
  await navigator.serviceWorker.register("/storage/worker.js", {scope: "/storage/"});
}

// A script that the browser may keep in its HTTP cache for a day. The test runner
// sees whether it is asked for again. `under` names the top-level site.
function loadCachedScript(under) {
  return new Promise(resolve => {
    const script = document.createElement("script");
    script.src = `/cached/storage.js?under=${under}`;
    script.onload = script.onerror = resolve;
    document.head.append(script);
  });
}

function embed(url) {
  const result = new Promise(resolve => {
    addEventListener("message", event => resolve(event.data), {once: true});
  });
  document.body.append(Object.assign(document.createElement("iframe"), {src: url}));
  return result;
}

async function run() {
  const found = await find();
  await store();
  if (isEmbedded) {
    await loadCachedScript(new URLSearchParams(location.search).get("under"));
    parent.postMessage(found, "*");
    return;
  }
  await loadCachedScript("top");
  report({
    found,
    embedded: await embed(`https://embed.example/storage.html?under=${location.host}`),
    notifications: Notification.permission,
  });
}

run().catch(error => (isEmbedded ? parent.postMessage({error: String(error)}, "*")
                                 : report({error: String(error)})));
