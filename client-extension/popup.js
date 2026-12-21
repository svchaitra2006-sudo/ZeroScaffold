document.getElementById("findBtn").addEventListener("click", async () => {
  const query = document.getElementById("userQuery").value.trim();
  const status = document.getElementById("status");

  if (!query) {
    status.innerText = "Please enter what you are looking for.";
    return;
  }

  status.innerText = "1. Scanning clickable elements...";

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });

  chrome.tabs.sendMessage(tab.id, { action: "SCAN_PAGE" }, async (response) => {
    if (chrome.runtime.lastError || !response) {
      status.innerText = "Error: Refresh the current webpage and try again.";
      return;
    }

    status.innerText = `2. Sent ${response.elements.length} elements to AI backend...`;

    try {
      const res = await fetch("http://127.0.0.1:8000/locate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: query,
          elements: response.elements
        })
      });

      const data = await res.json();

      if (data.target_id !== -1 && data.target_id !== undefined) {
        status.innerHTML = `<strong>Action:</strong> ${data.explanation}`;
        chrome.tabs.sendMessage(tab.id, {
          action: "HIGHLIGHT_ELEMENT",
          targetId: data.target_id
        });
      } else {
        status.innerText = "No matching action found on this page.";
      }
    } catch (err) {
      status.innerText = "Cannot reach AI backend. Make sure Dileep's server is running on port 8000.";
    }
  });
});