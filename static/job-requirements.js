(()=>{"use strict";
const API="/api/v1/recruitment",root=document.getElementById("publicjobs-enhanced");
if(!root)return;
const search=document.getElementById("job-search"),locationFilter=document.getElementById("job-location"),sort=document.getElementById("job-sort"),count=document.getElementById("job-result-count");
const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let jobs=[];
function render(){
 const term=(search.value||"").trim().toLowerCase(),loc=locationFilter.value;
 let filtered=jobs.filter(job=>{
  const haystack=[job.title,job.location,job.description,...(job.skills||[])].join(" ").toLowerCase();
  return (!term||haystack.includes(term))&&(!loc||job.location===loc);
 });
 if(sort.value==="title")filtered.sort((a,b)=>a.title.localeCompare(b.title));
 else filtered.sort((a,b)=>String(b.created_at||"").localeCompare(String(a.created_at||"")));
 count.textContent=filtered.length+" of "+jobs.length+" published "+(jobs.length===1?"role":"roles");
 root.innerHTML=filtered.map(job=>'<article class="public-job-card"><div><h3>'+esc(job.title)+'</h3><p class="job-location">'+esc(job.location||"Location not specified")+'</p></div><a class="linkbtn" href="/apply?job='+encodeURIComponent(job.id)+'">View role & apply</a><p class="job-description">'+esc(job.description)+'</p><div class="chips">'+(job.skills||[]).map(skill=>'<span class="chip">'+esc(skill)+'</span>').join("")+'</div></article>').join("")||'<div class="public-job-empty"><strong>'+(jobs.length?"No roles match your filters.":"No published roles at the moment.")+'</strong><p class="hint">'+(jobs.length?"Try another keyword or select All locations.":"Please check again soon for new opportunities.")+'</p></div>';
}
async function load(){
 root.innerHTML='<p class="hint">Loading published opportunities…</p>';
 try{
  const response=await fetch(API+"/jobs",{headers:{Accept:"application/json"}});
  if(!response.ok)throw new Error("We couldn't load job requirements right now. Please try again.");
  jobs=await response.json();
  const locations=[...new Set(jobs.map(j=>(j.location||"").trim()).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
  locationFilter.innerHTML='<option value="">All locations</option>'+locations.map(loc=>'<option value="'+esc(loc)+'">'+esc(loc)+'</option>').join("");
  render();
 }catch(error){
  count.textContent="Job requirements could not be loaded";
  root.innerHTML='<div class="public-job-empty"><p>'+esc(error.message)+'</p><button type="button" id="retry-jobs">Try again</button></div>';
  document.getElementById("retry-jobs").addEventListener("click",load);
 }
}
[search,locationFilter,sort].forEach(control=>control.addEventListener(control===search?"input":"change",render));
load();
})();