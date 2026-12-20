// Sends a page's results to the test runner, under the page's host and path.
function report(data) {
  return fetch("https://report.example/", {
    method: "POST",
    mode: "no-cors",
    body: JSON.stringify({page: location.host + location.pathname, data}),
  });
}
