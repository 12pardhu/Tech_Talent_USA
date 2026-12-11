(()=>{"use strict";
const API="/api/v1/recruitment",root=document.getElementById("publicjobs-enhanced"),count=document.getElementById("job-result-count");
if(!root)return;
const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function render(jobs){
 count.textContent=jobs.length+" published "+(jobs.length===1?"role":"roles");
 root.innerHTML=jobs.map(job=>'<article class="public-job-card"><div><h3>'+esc(job.title)+'</h3><p class="job-location">'+esc(job.location||"Location not specified")+'</p></div><a class="linkbtn" href="/apply?job='+encodeURIComponent(job.id)+'">Apply now</a><details class="public-jd-details"><summary>View full job description</summary><p class="job-description">'+esc(job.description)+'</p><div class="job-meta"><p><strong>Work Arrangement:</strong> '+esc(job.work_arrangement||"Not specified")+'</p><p><strong>Employment Type:</strong> '+esc(job.employment_type||"Not specified")+'</p><p><strong>Work Authorization:</strong> '+esc(job.work_authorization||"Not specified")+'</p><p><strong>Experience:</strong> '+esc(job.experience||"Not specified")+'</p></div><div class="chips">'+(job.skills||[]).map(skill=>'<span class="chip">'+esc(skill)+'</span>').join("")+'</div></details></article>').join("")||'<div class="public-job-empty"><strong>No published roles at the moment.</strong><p class="hint">Please check again soon for new opportunities.</p></div>';
}
async function load(){
 root.innerHTML='<p class="hint">Loading all published opportunities…</p>';
 try{
  const response=await fetch(API+"/jobs",{headers:{Accept:"application/json"}});
  if(!response.ok)throw new Error("We couldn't load job requirements right now. Please try again.");
  render(await response.json());
 }catch(error){
  count.textContent="Job requirements could not be loaded";
  root.innerHTML='<div class="public-job-empty"><p>'+esc(error.message)+'</p><button type="button" id="retry-jobs">Try again</button></div>';
  document.getElementById("retry-jobs").addEventListener("click",load);
 }
}
load();
})();