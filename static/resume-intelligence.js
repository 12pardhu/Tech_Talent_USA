(()=>{
const API="/api/v1/recruitment", $=s=>document.querySelector(s), token=()=>sessionStorage.getItem("ttusa_recruiter_token")||"";
const app=$("#ri-app"), authMessage=$("#ri-auth-message");
if(!token()){app.hidden=true;authMessage.hidden=false;return}
let lastAnalysis=null;
function message(text,ok=false){const el=$("#ri-message");el.textContent=text;el.className="message"+(ok?" success":"")}
function esc(value){return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
async function api(path,options={}){const response=await fetch(API+path,{...options,headers:{...(options.headers||{}),Authorization:"Bearer "+token()}});let data={};try{data=await response.json()}catch{}if(!response.ok)throw Error(data.detail||"Request failed ("+response.status+")");return data}
$("#ri-jd-file").addEventListener("change",async event=>{
 const file=event.target.files[0];if(!file)return;const status=$("#ri-jd-status");status.textContent="Extracting job description…";
 const form=new FormData();form.append("jd_file",file);
 try{const data=await api("/jobs/parse",{method:"POST",body:form});$("#ri-jd-text").value=data.extracted_text;$("#ri-jd-status").textContent="Extracted "+file.name+". Please review the text.";status.className="hint"}
 catch(error){status.textContent=error.message;status.className="message"}
});
$("#ri-resume").addEventListener("change",event=>{const file=event.target.files[0];$("#ri-resume-status").textContent=file?file.name+" · "+(file.size/1024/1024).toFixed(2)+" MB":"PDF or DOCX · Maximum 5 MB"});
function render(data){
 lastAnalysis=data;$("#ri-results").hidden=false;$("#ri-score").textContent=data.score+"%";
 $("#ri-metrics").innerHTML=[
  ["Supported",data.matched,"supported"],["Needs confirmation",data.partially_matched,"review"],["Not identified",data.not_identified,"missing"]
 ].map(([label,value,kind])=>'<article class="ri-metric '+kind+'"><strong>'+value+'</strong><span>'+label+'</span></article>').join("");
 $("#ri-skills").innerHTML=data.skills.map(item=>{
 const kind=item.status==="Supported"?"supported":item.status==="Needs confirmation"?"review":"missing";
 return '<article class="ri-skill '+kind+'"><div><strong>'+esc(item.skill)+'</strong><span class="ri-status">'+esc(item.status)+'</span></div><p>'+esc(item.evidence||"No matching phrase was identified in the extracted resume text.")+'</p></article>'
 }).join("");
 $("#ri-evidence").innerHTML=data.relevant_existing_lines.length?data.relevant_existing_lines.map(line=>'<p>'+esc(line)+'</p>').join(""):'<p class="hint">No exact skill evidence lines were identified. Review the original resume manually.</p>';
 $("#ri-draft-note").textContent=data.draft_note;$("#ri-engine-note").textContent=data.engine_notice;
 $("#ri-candidate-approved").checked=false;$("#ri-download").disabled=true;$("#ri-export-status").textContent="Candidate approval confirmation is required before export.";
 $("#ri-results").scrollIntoView({behavior:"smooth",block:"start"});
}
$("#ri-candidate-approved").addEventListener("change",event=>{const ready=!!event.target.checked&&!!lastAnalysis;$("#ri-download").disabled=!ready;$("#ri-export-status").textContent=ready?"Approval confirmed for this session. Generate the review DOCX.":"Candidate approval confirmation is required before export."});
$("#ri-form").addEventListener("submit",async event=>{
 event.preventDefault();const resume=$("#ri-resume").files[0],jd=$("#ri-jd-text").value.trim();if(!resume){message("Please select one candidate resume.");return}
 const button=$("#ri-analyze");button.disabled=true;button.textContent="Analyzing…";message("Extracting text and checking skill evidence…");
 const form=new FormData();form.append("jd_text",jd);form.append("required_skills",$("#ri-skills").value);form.append("resume_file",resume);
 try{const data=await api("/resume-intelligence/analyze",{method:"POST",body:form});render(data);message("Analysis complete. Review every evidence item before preparing a draft.",true)}
 catch(error){message(error.message);$("#ri-results").hidden=true}
 finally{button.disabled=false;button.textContent="Analyze resume"}
});
$("#ri-download").addEventListener("click",async()=>{
 if(!$("#ri-candidate-approved").checked||!lastAnalysis)return;
 const resume=$("#ri-resume").files[0],form=new FormData();form.append("jd_text",$("#ri-jd-text").value.trim());form.append("required_skills",$("#ri-skills").value);form.append("resume_file",resume);
 const button=$("#ri-download");button.disabled=true;button.textContent="Preparing DOCX…";
 try{const response=await fetch(API+"/resume-intelligence/draft",{method:"POST",headers:{Authorization:"Bearer "+token()},body:form});if(!response.ok){let detail="Could not generate the draft.";try{detail=(await response.json()).detail||detail}catch{}throw Error(detail)}
 const blob=await response.blob(),url=URL.createObjectURL(blob),anchor=document.createElement("a");anchor.href=url;anchor.download=(resume.name.replace(/\.(pdf|docx)$/i,"")||"candidate")+"-jd-review-draft.docx";document.body.appendChild(anchor);anchor.click();anchor.remove();URL.revokeObjectURL(url);$("#ri-export-status").textContent="DOCX review draft generated. Verify it with the candidate before submission.";
 }catch(error){$("#ri-export-status").textContent=error.message}
 finally{button.disabled=!$("#ri-candidate-approved").checked;button.textContent="Generate DOCX review draft"}
});
})();