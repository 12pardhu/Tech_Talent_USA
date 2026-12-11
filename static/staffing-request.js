(()=>{
 const form=document.querySelector("#staffing-request-form");
 if(!form)return;
 const status=document.querySelector("#staffing-status");
 const success=document.querySelector("#staffing-success");
 const button=form.querySelector('button[type="submit"]');
 form.addEventListener("submit",async event=>{
  event.preventDefault();
  if(!form.reportValidity()||button.disabled)return;
  const original=button.innerHTML;
  button.disabled=true;
  button.setAttribute("aria-busy","true");
  button.textContent="Submitting securely…";
  status.textContent="Sending your staffing request securely…";
  status.className="form-status is-pending";
  try{
   const response=await fetch("/api/staffing-requests",{
    method:"POST",
    body:new FormData(form),
    headers:{"Accept":"application/json"}
   });
   let result={};
   try{result=await response.json();}catch{}
   if(!response.ok)throw new Error(typeof result.detail==="string"?result.detail:"We could not submit your request. Please try again.");
   form.hidden=true;
   success.hidden=false;
   success.scrollIntoView({behavior:"smooth",block:"start"});
  }catch(error){
   status.textContent=error.message||"Something went wrong. Please try again or contact us directly.";
   status.className="form-status is-error";
  }finally{
   button.disabled=false;
   button.removeAttribute("aria-busy");
   button.innerHTML=original;
  }
 });
})();