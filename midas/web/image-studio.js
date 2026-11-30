/* Local retail product image studio. No network calls, uploads, paid APIs or source-image mutation. */
(function(){
  "use strict";
  var $=function(id){return document.getElementById(id);};
  var file=$("rs-file"), canvas=$("rs-canvas"), ctx=canvas.getContext("2d");
  if(!file||!canvas||!ctx)return;
  var source=null, sourceUrl=null;
  var sizes={square:[1200,1200],portrait:[1200,1500],landscape:[1600,900]};
  function status(s){$("rs-status").textContent=s;}
  function dims(){return sizes[$("rs-format").value]||sizes.square;}
  function background(w,h,kind){
    if(kind==="white"){ctx.fillStyle="#fff";ctx.fillRect(0,0,w,h);return;}
    var g=ctx.createLinearGradient(0,0,w,h);
    if(kind==="warm"){g.addColorStop(0,"#f7f3ec");g.addColorStop(.55,"#e9e2d7");g.addColorStop(1,"#d8d0c5");}
    else if(kind==="cool"){g.addColorStop(0,"#f6f8fa");g.addColorStop(.55,"#e8edf1");g.addColorStop(1,"#dce3e9");}
    else {g.addColorStop(0,"#29313c");g.addColorStop(.55,"#151b24");g.addColorStop(1,"#090d13");}
    ctx.fillStyle=g;ctx.fillRect(0,0,w,h);
    var glow=ctx.createRadialGradient(w*.5,h*.42,10,w*.5,h*.42,w*.58);
    glow.addColorStop(0,kind==="dark"?"rgba(255,255,255,.12)":"rgba(255,255,255,.7)");
    glow.addColorStop(1,"rgba(255,255,255,0)");
    ctx.fillStyle=glow;ctx.fillRect(0,0,w,h);
    var floor=ctx.createLinearGradient(0,h*.72,0,h);
    floor.addColorStop(0,"rgba(0,0,0,0)");floor.addColorStop(1,kind==="dark"?"rgba(0,0,0,.24)":"rgba(70,75,82,.08)");
    ctx.fillStyle=floor;ctx.fillRect(0,h*.7,w,h*.3);
  }
  function render(detail){
    var d=dims(),w=d[0],h=d[1];canvas.width=w;canvas.height=h;
    background(w,h,$("rs-background").value);
    if(!source){ctx.fillStyle="#78818c";ctx.font="600 28px system-ui";ctx.textAlign="center";ctx.fillText("Upload a product photo to preview",w/2,h/2);return;}
    var scale=(Number($("rs-scale").value)||80)/100;
    var maxW=w*scale,maxH=h*(detail ? .65 : .82);
    if($("rs-format").value==="landscape"){maxH=h*(detail?.68:.7);}
    var ratio=Math.min(maxW/source.width,maxH/source.height);
    var sw=source.width*ratio,sh=source.height*ratio,x=(w-sw)/2,y=(h-sh)/2-(detail?35:0);
    if(!detail){
      var shadow=(Number($("rs-shadow").value)||0)/100;
      if(shadow>0){ctx.save();ctx.filter="blur("+(12+shadow*28)+"px)";var sg=ctx.createRadialGradient(w/2,y+sh*.96,2,w/2,y+sh*.96,sw*.48);sg.addColorStop(0,"rgba(20,24,30,"+(.12+shadow*.28)+")");sg.addColorStop(1,"rgba(20,24,30,0)");ctx.fillStyle=sg;ctx.beginPath();ctx.ellipse(w/2,y+sh*.96,sw*.48,Math.max(12,sh*.065),0,0,Math.PI*2);ctx.fill();ctx.restore();}
    }
    ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality="high";
    ctx.drawImage(source,x,y,sw,sh);
    if(!detail){
      var lighting=$("rs-lighting").value;
      if(lighting==="softbox"||lighting==="bright"){
        var lx=ctx.createRadialGradient(w*.22,h*.12,5,w*.35,h*.3,w*.72);
        lx.addColorStop(0,lighting==="bright"?"rgba(255,255,255,.30)":"rgba(255,255,255,.19)");lx.addColorStop(1,"rgba(255,255,255,0)");ctx.fillStyle=lx;ctx.fillRect(0,0,w,h);
      }
      if(lighting==="premium"){
        var vg=ctx.createRadialGradient(w*.5,h*.42,w*.18,w*.5,h*.42,w*.78);vg.addColorStop(0,"rgba(0,0,0,0)");vg.addColorStop(1,"rgba(0,0,0,.13)");ctx.fillStyle=vg;ctx.fillRect(0,0,w,h);
      }
    }
    var title=$("rs-title").value.trim(),feature=$("rs-feature").value.trim();
    if(detail){
      var ink=$("rs-background").value==="dark"?"#fff":"#202833";
      ctx.fillStyle=ink;ctx.textAlign="center";ctx.font="700 "+Math.round(w*.035)+"px system-ui";
      if(title)ctx.fillText(title.slice(0,70),w/2,h*.83);
      ctx.font="500 "+Math.round(w*.021)+"px system-ui";
      if(feature)ctx.fillText(feature.slice(0,90),w/2,h*.89);
      ctx.fillStyle=$("rs-background").value==="dark"?"#aab5c2":"#697482";
      ctx.font="500 "+Math.round(w*.012)+"px system-ui";
      ctx.fillText("PRODUCT DETAILS PROVIDED BY SELLER",w/2,h*.95);
    }
  }
  function exportImage(detail){
    if(!source){status("Upload a product photo first.");return;}
    render(detail);
    canvas.toBlob(function(blob){
      if(!blob){status("Could not export this image. Try a smaller source photo.");return;}
      var url=URL.createObjectURL(blob),a=document.createElement("a");
      var safe=($("rs-title").value.trim()||"product").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"")||"product";
      a.href=url;a.download=safe+(detail?"-feature":"-retail-hero")+".jpg";
      document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(url);},1500);
      status(detail?"Feature graphic exported. Verify every seller-entered claim.":"Retail hero exported at "+canvas.width+" × "+canvas.height+" px.");
    },"image/jpeg",.94);
  }
  file.addEventListener("change",function(){
    var f=file.files&&file.files[0];if(!f)return;
    if(!/^image\/(jpeg|png|webp|avif)$/.test(f.type)){status("Use a JPG, PNG, WebP or AVIF image.");return;}
    if(f.size>20*1024*1024){status("That file is over 20 MB. Choose a smaller photo for reliable phone performance.");return;}
    if(sourceUrl)URL.revokeObjectURL(sourceUrl);
    sourceUrl=URL.createObjectURL(f);var img=new Image();
    img.onload=function(){source=img;render(false);status("Photo loaded locally. Original file remains unchanged.");};
    img.onerror=function(){status("Could not read that image. Try a JPG or PNG.");};
    img.src=sourceUrl;
  });
  ["rs-format","rs-background","rs-scale","rs-lighting","rs-shadow","rs-title","rs-feature"].forEach(function(id){$(id).addEventListener("input",function(){render(false);});});
  $("rs-download").addEventListener("click",function(){exportImage(false);});
  $("rs-download-detail").addEventListener("click",function(){exportImage(true);});
  window.addEventListener("beforeunload",function(){if(sourceUrl)URL.revokeObjectURL(sourceUrl);});
  render(false);
})();