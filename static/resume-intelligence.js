(()=>{
const API="/api/v1/recruitment", $=s=>document.querySelector(s);
const app=$("#ri-app"), authMessage=$("#ri-auth-message");
app.hidden=true;authMessage.hidden=false;authMessage.textContent="Checking your recruiter session…";
let lastAnalysis=null;
function message(text,ok=false){const el=$("#ri-message");el.textContent=text;el.className="message"+(ok?" success":"")}
async function api(path,options={}){const response=await fetch(API+path,{...options,credentials:"same-origin",headers:{...(options.headers||{})}});let data={};try{data=await response.json()}catch{}if(!response.ok)throw Error(data.detail||"Request failed ("+response.status+")");return data}
async function bootstrap(){try{await api("/recruiter/me");app.hidden=false;authMessage.hidden=true}catch(error){app.hidden=true;authMessage.hidden=false;authMessage.textContent="Your recruiter session is not active. Sign in to the recruiter workspace, then reopen Resume Intelligence."}}

$("#ri-jd-file").addEventListener("change",async event=>{
 const file=event.target.files[0];if(!file)return;const status=$("#ri-jd-status");status.textContent="Extracting job description…";
 const form=new FormData();form.append("jd_file",file);
 try{const data=await api("/jobs/parse",{method:"POST",body:form});$("#ri-jd-text").value=data.extracted_text;status.textContent="Extracted "+file.name+" — review the JD before analysis."}
 catch(error){status.textContent=error.message}
});
$("#ri-resume").addEventListener("change",event=>{const file=event.target.files[0];$("#ri-resume-status").textContent=file?file.name+" · "+(file.size/1024/1024).toFixed(2)+" MB":"PDF or DOCX · Maximum 5 MB"});
function render(data){
 lastAnalysis=data;$("#ri-results").hidden=false;$("#ri-score").textContent=data.score+"%";
 $("#ri-metrics").innerHTML=[["Matched",data.matched],["Partially matched",data.partially_matched],["Missing",data.not_identified]].map(([label,value])=>'<article class="ri-metric"><strong>'+value+'</strong><span>'+label+'</span></article>').join("");
 const missing=data.skills.filter(x=>x.status==="Not identified"||x.status==="Needs confirmation");
 $("#ri-missing").innerHTML='<h3>Missing or unconfirmed skills</h3>'+(missing.length?'<div class="ri-gap-list">'+missing.map(x=>'<div class="ri-gap"><strong>'+escapeHtml(x.skill)+'</strong><span>'+escapeHtml(x.status)+'</span></div>').join("")+'</div>':'<p class="hint">No missing skills were identified by the current matching check.</p>');
 const lines=String(data.resume_text||"").split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
 const relevant=new Set(data.relevant_existing_lines||[]);
 const ordered=[...lines.filter(x=>relevant.has(x)),...lines.filter(x=>!relevant.has(x))];
 $("#ri-draft-text").value=ordered.join("\n");
 $("#ri-confirmed-details").value="";
 $("#ri-export-status").textContent="Review and edit the draft before downloading.";
 $("#ri-results").scrollIntoView({behavior:"smooth",block:"start"});
}
function escapeHtml(value){return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
$("#ri-form").addEventListener("submit",async event=>{
 event.preventDefault();const resume=$("#ri-resume").files[0],jd=$("#ri-jd-text").value.trim();if(!resume){message("Please select a candidate resume.");return}
 const button=$("#ri-analyze");button.disabled=true;button.textContent="Analyzing…";message("Comparing the resume with the job description…");
 const form=new FormData();form.append("jd_text",jd);form.append("resume_file",resume);
 try{const data=await api("/resume-intelligence/analyze",{method:"POST",body:form});render(data);message("Skill-gap analysis is ready. Review the editable draft below.",true)}
 catch(error){message(error.message);$("#ri-results").hidden=true}
 finally{button.disabled=false;button.textContent="Find missing skills"}
});
$("#ri-add-details").addEventListener("click",()=>{
 const details=$("#ri-confirmed-details").value.trim();if(!details){$("#ri-export-status").textContent="Add candidate-confirmed details first.";return}
 const draft=$("#ri-draft-text");const section="\n\nADDITIONAL JD-ALIGNED EXPERIENCE (CANDIDATE-CONFIRMED)\n"+details;
 draft.value=draft.value.trimEnd()+section;$("#ri-confirmed-details").value="";$("#ri-export-status").textContent="Confirmed details added. Review the complete draft before downloading.";
});
$("#ri-download").addEventListener("click",async()=>{
 const resume=$("#ri-resume").files[0],draft=$("#ri-draft-text").value.trim();if(!lastAnalysis||!resume||!draft){$("#ri-export-status").textContent="Run the analysis and review the draft first.";return}
 const form=new FormData();form.append("jd_text",$("#ri-jd-text").value.trim());form.append("resume_file",resume);form.append("draft_text",draft);
 const button=$("#ri-download");button.disabled=true;button.textContent="Preparing DOCX…";
 try{const response=await fetch(API+"/resume-intelligence/draft",{method:"POST",credentials:"same-origin",body:form});if(!response.ok){let detail="Could not generate the updated resume.";try{detail=(await response.json()).detail||detail}catch{}throw Error(detail)}
 const blob=await response.blob(),url=URL.createObjectURL(blob),anchor=document.createElement("a");anchor.href=url;anchor.download=(resume.name.replace(/\.(pdf|docx)$/i,"")||"candidate")+"-updated-resume.docx";document.body.appendChild(anchor);anchor.click();anchor.remove();URL.revokeObjectURL(url);$("#ri-export-status").textContent="Updated resume downloaded.";
 }catch(error){$("#ri-export-status").textContent=error.message}
 finally{button.disabled=false;button.textContent="Download updated resume (DOCX)"}
});
bootstrap();
})();
