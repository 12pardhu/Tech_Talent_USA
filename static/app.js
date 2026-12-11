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
 form.addEventListener("submit",async e=>{
  e.preventDefault();
  const selectedJob=matchSelect?.value;
  if(selectedJob&&!resume?.files?.length){resume.setCustomValidity("Upload your PDF or DOCX resume to apply for this role.");resume.reportValidity();return;}
  if(!form.reportValidity()||button.disabled)return;
  const original=button.innerHTML;
  button.disabled=true;button.setAttribute("aria-busy","true");button.textContent="Submitting securely…";
  status.textContent=selectedJob?"Submitting your application…":"Please wait while we send your profile.";
  status.className="form-status is-pending";
  try{
   let matchResult=null,profileWarning="";
   if(selectedJob){
    const applicationData=new FormData(form);
    applicationData.set("website","");
    const applicationResponse=await fetch("/api/v1/recruitment/jobs/"+encodeURIComponent(selectedJob)+"/applications",{
     method:"POST",body:applicationData,headers:{"Accept":"application/json"}
    });
    let applicationBody={};try{applicationBody=await applicationResponse.json();}catch{}
    if(!applicationResponse.ok)throw new Error(applicationBody.detail||"We could not submit your application. Please refresh the jobs list and try again.");
    matchResult=applicationBody;
    // The job application is the primary transaction. Save the wider candidate
    // profile afterwards; the backend suppresses generic emails for this path.
    const profileResponse=await fetch("/api/enquiries",{
     method:"POST",body:new FormData(form),headers:{"Accept":"application/json"}
    });
    if(!profileResponse.ok){
     let profileBody={};try{profileBody=await profileResponse.json();}catch{}
     profileWarning=typeof profileBody.detail==="string"?profileBody.detail:"Additional profile details could not be saved.";
    }
   }else{
    const profileResponse=await fetch("/api/enquiries",{
     method:"POST",body:new FormData(form),headers:{"Accept":"application/json"}
    });
    let profileBody={};try{profileBody=await profileResponse.json();}catch{}
    if(!profileResponse.ok)throw new Error(typeof profileBody.detail==="string"?profileBody.detail:"We could not submit your profile. Please try again.");
   }
   const reportUrl=matchResult?.report_token?"/candidate-report?token="+encodeURIComponent(matchResult.report_token):null;
   const popupMessage=selectedJob
    ?(profileWarning
      ?"Your application was submitted successfully. Your resume and application are saved, but some additional profile details could not be saved: "+profileWarning
      :"Your application and candidate profile were submitted successfully. Your resume match report is ready.")
    :"Your registration was successful. Your profile has been received.";
   status.textContent=popupMessage;
   status.className="form-status is-success";
   if(reportUrl){
    const link=document.createElement("a");link.href=reportUrl;link.textContent="View your private resume match report";
    link.className="match-report-link";link.style.display="inline-block";link.style.marginTop="10px";link.style.fontWeight="700";
    status.append(document.createElement("br"),link);
   }
   showRegistrationPopup(popupMessage,reportUrl);
   form.reset();
  }catch(err){
   status.textContent=err.message||"Something went wrong. Please try again, or contact us directly.";
   status.className="form-status is-error";
  }finally{
   button.disabled=false;button.removeAttribute("aria-busy");button.innerHTML=original;
  }
 });
}
const reveal=document.querySelectorAll(".section,.stats,.hero-copy,.hero-art");
if("IntersectionObserver" in window&&!window.matchMedia("(prefers-reduced-motion: reduce)").matches){const observer=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting){e.target.classList.add("is-visible");observer.unobserve(e.target);}}),{threshold:.12});reveal.forEach(el=>{el.classList.add("reveal-ready");observer.observe(el);});}else reveal.forEach(el=>el.classList.add("is-visible"));


// Subtle pointer parallax for the 3D hero scene (disabled on touch/reduced-motion).
(()=>{const scene=document.getElementById("hero-scene");if(!scene||!("matchMedia" in window)||window.matchMedia("(prefers-reduced-motion: reduce)").matches||!("PointerEvent" in window))return;const fine=window.matchMedia("(pointer:fine)").matches;if(!fine)return;const reset=()=>{scene.style.transform="";};scene.addEventListener("pointermove",e=>{const r=scene.getBoundingClientRect(),x=(e.clientX-r.left)/r.width-.5,y=(e.clientY-r.top)/r.height-.5;scene.style.transform=`rotateX(${-y*3}deg) rotateY(${x*4}deg)`;});scene.addEventListener("pointerleave",reset);})();
