// Tech Talent USA — Phase 1 accessible interactions and candidate form UX.
// Handle failed partner-logo images without inline event handlers.
document.addEventListener("error",event=>{
 const image=event.target;
 if(image instanceof HTMLImageElement&&image.hasAttribute("data-hide-on-error"))image.style.display="none";
},true);
const cleanUrl=new URL(window.location.href);let removedTrackingParams=false;
for(const key of [...cleanUrl.searchParams.keys()])if(/^utm_/i.test(key)||["gclid","fbclid","msclkid"].includes(key.toLowerCase())){cleanUrl.searchParams.delete(key);removedTrackingParams=true;}
if(removedTrackingParams)window.history.replaceState({},document.title,cleanUrl.pathname+(cleanUrl.search?cleanUrl.search:"")+cleanUrl.hash);
const menu=document.getElementById("menu"),nav=document.getElementById("site-nav");
menu?.addEventListener("click",()=>{const open=nav.classList.toggle("open");menu.setAttribute("aria-expanded",String(open));menu.setAttribute("aria-label",open?"Close navigation menu":"Open navigation menu");menu.textContent=open?"✕":"☰";});
document.getElementById("year").textContent=new Date().getFullYear();
nav?.querySelectorAll("a").forEach(a=>a.addEventListener("click",()=>{nav.classList.remove("open");menu?.setAttribute("aria-expanded","false");menu?.setAttribute("aria-label","Open navigation menu");if(menu)menu.textContent="☰";}));
const targets={"/about":"about","/services":"services","/how-we-work":"process","/contact":"contact"},target=targets[location.pathname.replace(/\/$/,"")];
if(target)requestAnimationFrame(()=>document.getElementById(target)?.scrollIntoView({behavior:"instant",block:"start"}));

const registrationModal=document.getElementById("registration-success-modal");
const registrationModalMessage=document.getElementById("registration-success-message");
const registrationModalReport=document.getElementById("registration-success-report");
const registrationModalClose=document.getElementById("registration-success-close");
function closeRegistrationPopup(){if(!registrationModal)return;registrationModal.hidden=true;document.body.classList.remove("modal-open");}
function showRegistrationPopup(message,reportUrl){
 if(!registrationModal)return;
 registrationModalMessage.textContent=message;
 registrationModalReport.hidden=!reportUrl;
 registrationModalReport.href=reportUrl||"#";
 registrationModal.hidden=false;
 document.body.classList.add("modal-open");
 registrationModalClose?.focus();
}
registrationModalClose?.addEventListener("click",closeRegistrationPopup);
registrationModal?.addEventListener("click",event=>{if(event.target===registrationModal)closeRegistrationPopup();});
document.addEventListener("keydown",event=>{if(event.key==="Escape"&&registrationModal&&!registrationModal.hidden)closeRegistrationPopup();});

const form=document.getElementById("enquiry-form");
if(form){
 const status=document.getElementById("form-status"),button=form.querySelector('button[type="submit"]'),resume=form.querySelector('input[name="resume"]');
 resume?.addEventListener("change",()=>{const file=resume.files?.[0];if(file&&file.size>5242880){resume.setCustomValidity("Please choose a file that is 5 MB or smaller.");resume.reportValidity();resume.value="";}else resume.setCustomValidity("");});
 const matchSelect=form.querySelector('select[name="match_job_id"]');
 if(matchSelect){fetch("/api/v1/recruitment/jobs").then(r=>r.ok?r.json():[]).then(jobs=>{jobs.forEach(job=>{const option=document.createElement("option");option.value=job.id;option.textContent=job.title+(job.location?" — "+job.location:"");matchSelect.append(option);});if(!jobs.length){const option=document.createElement("option");option.disabled=true;option.textContent="No published jobs available yet";matchSelect.append(option);}}).catch(()=>{});}
 matchSelect?.addEventListener("change",()=>resume?.setCustomValidity(""));
 form.addEventListener("submit",async e=>{e.preventDefault();if(matchSelect?.value&&!resume?.files?.length){resume.setCustomValidity("Upload your PDF or DOCX resume to receive a JD + Resume Match.");resume.reportValidity();return;}if(!form.reportValidity()||button.disabled)return;const original=button.innerHTML;button.disabled=true;button.setAttribute("aria-busy","true");button.textContent="Submitting securely…";status.textContent="Please wait while we send your profile.";status.className="form-status is-pending";
  try{const profileResponse=await fetch("/api/enquiries",{method:"POST",body:new FormData(form),headers:{"Accept":"application/json"}});let profileResult={};try{profileResult=await profileResponse.json();}catch{}if(!profileResponse.ok)throw new Error(typeof profileResult.detail==="string"?profileResult.detail:"We could not submit your profile. Please try again.");
   let matchResult=null,matchError="";const selectedJob=matchSelect?.value;
   if(selectedJob){try{const matchData=new FormData();matchData.append("name",form.elements.name.value);matchData.append("email",form.elements.email.value);matchData.append("phone",form.elements.phone.value);matchData.append("consent","true");matchData.append("resume",resume.files[0]);matchData.append("website","");const matchResponse=await fetch("/api/v1/recruitment/jobs/"+encodeURIComponent(selectedJob)+"/applications",{method:"POST",body:matchData,headers:{"Accept":"application/json"}});let matchBody={};try{matchBody=await matchResponse.json();}catch{}if(!matchResponse.ok)throw new Error(matchBody.detail||"Resume matching is temporarily unavailable.");matchResult=matchBody;}catch(err){matchError=err.message||"Resume matching is temporarily unavailable.";}}
   status.textContent=selectedJob?(matchResult?"Your profile was received and your resume match is ready. ":"Your profile was received. "+matchError+" "):"Thank you! Your profile has been received. Our team may contact you if a relevant opportunity comes up.";
   if(matchResult?.report_token){const link=document.createElement("a");link.href="/candidate-report?token="+encodeURIComponent(matchResult.report_token);link.textContent="View your private resume match report";link.className="match-report-link";link.style.display="inline-block";link.style.marginTop="10px";link.style.fontWeight="700";status.append(document.createElement("br"),link);}
   status.className="form-status is-success";const reportUrl=matchResult?.report_token?"/candidate-report?token="+encodeURIComponent(matchResult.report_token):null;const popupMessage=selectedJob?(matchResult?"Your profile has been received. Your resume match report is ready, ":"Your profile has been received, but resume matching could not be completed: "+matchError+""):"Your registration was successful.";showRegistrationPopup(popupMessage,reportUrl);form.reset();}
  catch(err){status.textContent=err.message||"Something went wrong. Please try again, or contact us directly.";status.className="form-status is-error";}
  finally{button.disabled=false;button.removeAttribute("aria-busy");button.innerHTML=original;}
 });
}
const reveal=document.querySelectorAll(".section,.stats,.hero-copy,.hero-art");
if("IntersectionObserver" in window&&!window.matchMedia("(prefers-reduced-motion: reduce)").matches){const observer=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting){e.target.classList.add("is-visible");observer.unobserve(e.target);}}),{threshold:.12});reveal.forEach(el=>{el.classList.add("reveal-ready");observer.observe(el);});}else reveal.forEach(el=>el.classList.add("is-visible"));


// Subtle pointer parallax for the 3D hero scene (disabled on touch/reduced-motion).
(()=>{const scene=document.getElementById("hero-scene");if(!scene||!("matchMedia" in window)||window.matchMedia("(prefers-reduced-motion: reduce)").matches||!("PointerEvent" in window))return;const fine=window.matchMedia("(pointer:fine)").matches;if(!fine)return;const reset=()=>{scene.style.transform="";};scene.addEventListener("pointermove",e=>{const r=scene.getBoundingClientRect(),x=(e.clientX-r.left)/r.width-.5,y=(e.clientY-r.top)/r.height-.5;scene.style.transform=`rotateX(${-y*3}deg) rotateY(${x*4}deg)`;});scene.addEventListener("pointerleave",reset);})();
