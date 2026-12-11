(() => {
  if (!("serviceWorker" in navigator)) return;

  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/service-worker.js", { scope: "/" })
      .catch((error) => console.warn("Tech Talent USA offline shell registration failed:", error));
  });

  const standalone = window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;
  if (standalone) return;

  let installPrompt = null;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ttusa-install-app";
  button.textContent = "Install app";
  button.setAttribute("aria-label", "Install Tech Talent USA app");
  button.hidden = true;
  document.addEventListener("DOMContentLoaded", () => document.body.appendChild(button));

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    button.hidden = false;
  });

  button.addEventListener("click", async () => {
    if (installPrompt) {
      installPrompt.prompt();
      await installPrompt.userChoice;
      installPrompt = null;
      button.hidden = true;
      return;
    }

    const ua = navigator.userAgent || "";
    const isAppleMobile = /iPhone|iPad|iPod/i.test(ua);
    const isSafariMac = /Macintosh/i.test(ua) && /Safari/i.test(ua) && !/Chrome|Chromium/i.test(ua);
    const guidance = isAppleMobile
      ? "To install: tap Share, then choose Add to Home Screen."
      : isSafariMac
        ? "To install on macOS: in Safari, choose File > Add to Dock."
        : "To install: open your browser menu and choose Install app or Add to Home screen.";
    window.alert(guidance);
  });

  window.addEventListener("appinstalled", () => {
    button.hidden = true;
    installPrompt = null;
  });
})();