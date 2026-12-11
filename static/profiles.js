(()=> {
  const API = "/api/v1/recruitment";
  const panel = document.querySelector("#profiles");
  if (!panel) return;
  const list = document.querySelector("#profilelist");
  const detail = document.querySelector("#profiledetail");
  const search = document.querySelector("#profileSearch");
  let profiles = [];
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
    "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
  })[char]);
  async function request(path) {
    const response = await fetch(API + path, {credentials:"same-origin", headers:{Accept:"application/json"}});
    let data = {};
    try { data = await response.json(); } catch {}
    if (!response.ok) throw new Error(data.detail || "Unable to load candidate profiles.");
    return data;
  }
  function render() {
    const term = (search?.value || "").trim().toLowerCase();
    const rows = profiles.filter(profile =>
      [profile.name,profile.email,profile.phone,profile.skills,profile.location,profile.experience]
        .some(value => String(value || "").toLowerCase().includes(term))
    );
    list.innerHTML = rows.length ? rows.map(profile => `
      <article class="candidate">
        <div class="topline"><div><h3>${escapeHtml(profile.name)}</h3>
        <p class="hint">${escapeHtml(profile.email)} · ${escapeHtml(profile.phone)}</p></div>
        <strong>${new Date(profile.created_at).toLocaleString()}</strong></div>
        <p>${escapeHtml(profile.experience || "Experience not provided")} · ${escapeHtml(profile.location || "Location not provided")}</p>
        <p><strong>Skills:</strong> ${escapeHtml(profile.skills || "Not provided")}</p>
        <p class="hint">${profile.has_resume ? "Resume attached" : "No resume attached"}</p>
        <button type="button" data-profile-id="${profile.id}">View profile</button>
      </article>`).join("") : '<p class="hint">No candidate profiles match this search.</p>';
    list.querySelectorAll("[data-profile-id]").forEach(button =>
      button.addEventListener("click", () => showDetail(button.dataset.profileId))
    );
  }
  async function load() {
    list.textContent = "Loading candidate profiles…";
    try { profiles = await request("/recruiter/profiles"); render(); }
    catch (error) { list.textContent = error.message; }
  }
  async function showDetail(id) {
    try {
      const profile = await request("/recruiter/profiles/" + encodeURIComponent(id));
      detail.hidden = false;
      detail.innerHTML = `
        <button type="button" class="secondary" id="profileBack">← Back to profiles</button>
        <h2>${escapeHtml(profile.name)}</h2>
        <p>${escapeHtml(profile.email)} · ${escapeHtml(profile.phone)}</p>
        <p><strong>WhatsApp:</strong> ${escapeHtml(profile.whatsapp_number || "Not provided")}</p>
        <p><strong>Experience:</strong> ${escapeHtml(profile.experience || "Not provided")}</p>
        <p><strong>Location:</strong> ${escapeHtml(profile.location || "Not provided")}</p>
        <p><strong>Skills:</strong> ${escapeHtml(profile.skills || "Not provided")}</p>
        <p><strong>Additional details:</strong> ${escapeHtml(profile.message || "Not provided")}</p>
        <p><strong>Resume:</strong> ${escapeHtml(profile.resume_filename || "Not uploaded")}</p>
        <p class="hint">Submitted: ${new Date(profile.created_at).toLocaleString()}</p>
        ${profile.has_resume ? '<button type="button" id="downloadProfileResume">Download resume</button>' : ""}
      `;
      document.querySelector("#profileBack").addEventListener("click", () => { detail.hidden = true; });
      const download = document.querySelector("#downloadProfileResume");
      if (download) download.addEventListener("click", async () => {
        try {
          const response = await fetch(API + "/recruiter/profiles/" + encodeURIComponent(id) + "/resume", {credentials:"same-origin"});
          if (!response.ok) throw new Error("Resume download failed.");
          const blob = await response.blob();
          const url = URL.createObjectURL(blob);
          const anchor = document.createElement("a");
          anchor.href = url;
          anchor.download = profile.resume_filename || "candidate-resume";
          document.body.appendChild(anchor); anchor.click(); anchor.remove();
          URL.revokeObjectURL(url);
        } catch (error) { alert(error.message); }
      });
      detail.scrollIntoView({behavior:"smooth",block:"start"});
    } catch (error) { list.textContent = error.message; }
  }
  search?.addEventListener("input", render);
  document.querySelector("#refreshProfiles")?.addEventListener("click", load);
  document.querySelectorAll("[data-tab]").forEach(button => button.addEventListener("click", () => {
    const selected = button.dataset.tab === "profiles";
    panel.hidden = !selected;
    if (selected) { detail.hidden = true; load(); }
  }, true));
  document.querySelector("#logout")?.addEventListener("click", () => { panel.hidden = true; });
  document.querySelector("#login")?.addEventListener("submit", () => { panel.hidden = true; });
})();
