(()=>{
 const API="/api/v1/recruitment";
 const panel=document.querySelector("#staffing-requests");
 if(!panel)return;
 const list=document.querySelector("#staffingRequestList");
 const detail=document.querySelector("#staffingRequestDetail");
 const search=document.querySelector("#staffingRequestSearch");
 let requests=[];
 const escapeHtml=value=>String(value??"").replace(/[&<>"']/g,char=>({
  "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
 })[char]);
 async function request(path){
  const response=await fetch(API+path,{credentials:"same-origin",headers:{Accept:"application/json"}});
  let data={};try{data=await response.json();}catch{}
  if(!response.ok)throw new Error(data.detail||"Unable to load staffing requests.");
  return data;
 }
 function render(){
  const term=(search?.value||"").trim().toLowerCase();
  const rows=requests.filter(item=>
   [item.company,item.contact,item.email,item.job_title,item.skills,item.location]
    .some(value=>String(value||"").toLowerCase().includes(term))
  );
  list.innerHTML=rows.length?rows.map(item=>`
   <article class="candidate">
    <div class="topline"><div><h3>${escapeHtml(item.company)} — ${escapeHtml(item.job_title)}</h3>
    <p class="hint">${escapeHtml(item.contact)} · ${escapeHtml(item.email)} · ${escapeHtml(item.phone)}</p></div>
    <strong>${new Date(item.created_at).toLocaleString()}</strong></div>
    <p>${escapeHtml(item.location)} · ${escapeHtml(item.positions)} position(s) · ${escapeHtml(item.work_arrangement)} · ${escapeHtml(item.employment_type)}</p>
    <p><strong>Status:</strong> ${escapeHtml(item.staffing_status||"new")}</p>
    <p><strong>Skills:</strong> ${escapeHtml(item.skills)}</p>
    <p class="hint">${item.has_jd?"Job description attached":"No JD attached"}</p>
    <button type="button" data-staffing-request-id="${item.id}">View request</button>
   </article>`).join(""):'<p class="hint">No staffing requests match this search.</p>';
  list.querySelectorAll("[data-staffing-request-id]").forEach(button=>
   button.addEventListener("click",()=>showDetail(button.dataset.staffingRequestId))
  );
 }
 async function load(){
  list.textContent="Loading staffing requests…";
  try{requests=await request("/recruiter/staffing-requests");render();}
  catch(error){list.textContent=error.message;}
 }
 async function showDetail(id){
  try{
   const item=await request("/recruiter/staffing-requests/"+encodeURIComponent(id));
   detail.hidden=false;
   detail.innerHTML=`
    <button type="button" class="secondary" id="staffingRequestBack">← Back to requests</button>
    <h2>${escapeHtml(item.company)} — ${escapeHtml(item.job_title)}</h2>
    <p><strong>Contact:</strong> ${escapeHtml(item.contact)} · <a href="mailto:${encodeURIComponent(item.email)}">${escapeHtml(item.email)}</a> · ${escapeHtml(item.phone)}</p>
    <p><strong>Positions:</strong> ${escapeHtml(item.positions)} · <strong>Location:</strong> ${escapeHtml(item.location)}</p>
    <p><strong>Work arrangement:</strong> ${escapeHtml(item.work_arrangement)} · <strong>Employment type:</strong> ${escapeHtml(item.employment_type)}</p>
    <p><strong>Experience:</strong> ${escapeHtml(item.experience||"Not specified")}</p>
    <p><strong>Required skills:</strong> ${escapeHtml(item.skills)}</p>
    <p><strong>Additional details:</strong> ${escapeHtml(item.message||"None provided")}</p>
    <p><strong>JD:</strong> ${escapeHtml(item.jd_filename||"Not attached")}</p>
    <p class="hint">Received: ${new Date(item.created_at).toLocaleString()} · Updated: ${new Date(item.staffing_updated_at||item.created_at).toLocaleString()}</p>
    <label>Request status<select id="staffingRequestStatus">
     <option value="new" ${item.staffing_status==="new"?"selected":""}>New</option>
     <option value="reviewing" ${item.staffing_status==="reviewing"?"selected":""}>Reviewing</option>
     <option value="in_progress" ${item.staffing_status==="in_progress"?"selected":""}>In progress</option>
     <option value="filled" ${item.staffing_status==="filled"?"selected":""}>Filled</option>
     <option value="closed" ${item.staffing_status==="closed"?"selected":""}>Closed</option>
    </select></label>
    <label>Internal recruiter notes<textarea id="staffingRequestNotes" rows="3" maxlength="3000">${escapeHtml(item.staffing_internal_notes||"")}</textarea></label>
    <button type="button" id="saveStaffingRequest">Save request update</button>
    ${item.has_jd?'<button type="button" id="downloadStaffingJd">Download Job Description</button>':""}
   `;
   document.querySelector("#staffingRequestBack").addEventListener("click",()=>{detail.hidden=true;});
   document.querySelector("#saveStaffingRequest").addEventListener("click",async()=>{
    const saveButton=document.querySelector("#saveStaffingRequest");
    saveButton.disabled=true;
    try{
     const response=await fetch(API+"/recruiter/staffing-requests/"+encodeURIComponent(id)+"/status",{
      method:"PATCH",credentials:"same-origin",
      headers:{"Content-Type":"application/json","Accept":"application/json"},
      body:JSON.stringify({
       status:document.querySelector("#staffingRequestStatus").value,
       internal_notes:document.querySelector("#staffingRequestNotes").value
      })
     });
     let result={};try{result=await response.json();}catch{}
     if(!response.ok)throw new Error(result.detail||"Could not update staffing request.");
     await load();
     await showDetail(id);
    }catch(error){alert(error.message);}
    finally{saveButton.disabled=false;}
   });
   const download=document.querySelector("#downloadStaffingJd");
   if(download)download.addEventListener("click",async()=>{
    try{
     const response=await fetch(API+"/recruiter/staffing-requests/"+encodeURIComponent(id)+"/jd",{credentials:"same-origin"});
     if(!response.ok)throw new Error("Job description download failed.");
     const blob=await response.blob(),url=URL.createObjectURL(blob),anchor=document.createElement("a");
     anchor.href=url;anchor.download=item.jd_filename||"job-description";document.body.appendChild(anchor);anchor.click();anchor.remove();URL.revokeObjectURL(url);
    }catch(error){alert(error.message);}
   });
   detail.scrollIntoView({behavior:"smooth",block:"start"});
  }catch(error){list.textContent=error.message;}
 }
 search?.addEventListener("input",render);
 document.querySelector("#refreshStaffingRequests")?.addEventListener("click",load);
 document.querySelectorAll("[data-tab]").forEach(button=>button.addEventListener("click",()=>{
  const selected=button.dataset.tab==="staffing-requests";
  panel.hidden=!selected;
  if(selected){detail.hidden=true;load();}
 },true));
 document.querySelector("#logout")?.addEventListener("click",()=>{panel.hidden=true;});
 document.querySelector("#login")?.addEventListener("submit",()=>{panel.hidden=true;});
})();