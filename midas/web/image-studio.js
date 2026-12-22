/* Local retail product image studio. No network calls, uploads, paid APIs or source-image mutation. */
(function(){
  "use strict";
  var $=function(id){return document.getElementById(id);};
  var file=$("rs-file"), canvas=$("rs-canvas"), ctx=canvas.getContext("2d");
  if(!file||!canvas||!ctx)return;
  var source=null, sourceUrl=null;
  var sizes={square:[1,1],portrait:[4,5],landscape:[16,9]};
  function applyPreset(){var p=$("rs-preset").value;if(p==="gallery")$("rs-format").value="portrait";else if(p==="banner")$("rs-format").value="landscape";else $("rs-format").value="square";if(p==="amazon"||p==="walmart"){$("rs-background").value="white";$("rs-lighting").value="none";$("rs-shadow").value="0";}render(false);}
  function status(s){$("rs-status").textContent=s;}
  function dims(){var d=sizes[$("rs-format").value]||sizes.square;var n=Number($("rs-resolution").value)||2000;return [n,Math.round(n*d[1]/d[0])];}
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
    var scale=(Number($("rs-scale").value)||85)/100;
    var maxW=w*scale,maxH=h*(detail ? .65 : .86);
    if($("rs-format").value==="landscape"){maxH=h*(detail?.68:.7);}
    var angle=(Number($("rs-rotate").value)||0)*Math.PI/180;
    var ca=Math.abs(Math.cos(angle)),sa=Math.abs(Math.sin(angle));
    var ratio=Math.min(maxW/(source.width*ca+source.height*sa),maxH/(source.height*ca+source.width*sa));
    var sw=source.width*ratio,sh=source.height*ratio;
    var x=(w-sw)/2+w*(Number($("rs-x").value)||0)/100,y=(h-sh)/2+h*(Number($("rs-y").value)||0)/100-(detail?35:0);
    if(!detail){
      var retailHero=$("rs-preset").value==="amazon"||$("rs-preset").value==="walmart";
      var shadow=retailHero?0:(Number($("rs-shadow").value)||0)/100;
      if(shadow>0){ctx.save();ctx.filter="blur("+(12+shadow*28)+"px)";var sg=ctx.createRadialGradient(w/2,y+sh*.96,2,w/2,y+sh*.96,sw*.48);sg.addColorStop(0,"rgba(20,24,30,"+(.12+shadow*.28)+")");sg.addColorStop(1,"rgba(20,24,30,0)");ctx.fillStyle=sg;ctx.beginPath();ctx.ellipse(w/2,y+sh*.96,sw*.48,Math.max(12,sh*.065),0,0,Math.PI*2);ctx.fill();ctx.restore();}
    }
    ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality="high";
    ctx.save();ctx.filter="brightness("+(Number($("rs-brightness").value)||100)+"%) contrast("+(Number($("rs-contrast").value)||100)+"%) saturate("+(Number($("rs-saturation").value)||100)+"%)";ctx.translate(x+sw/2,y+sh/2);ctx.rotate(angle);ctx.drawImage(source,-sw/2,-sh/2,sw,sh);ctx.restore();
    if(!detail){
      var lighting=($("rs-preset").value==="amazon"||$("rs-preset").value==="walmart")?"none":$("rs-lighting").value;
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
      a.href=url;var ext=$("rs-output").value||"jpg";a.download=safe+(detail?"-feature":"-"+$("rs-preset").value+"-main")+"."+ext;
      document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(url);},1500);
      status(detail?"Feature graphic exported. Verify every seller-entered claim.":"Retail hero exported at "+canvas.width+" × "+canvas.height+" px.");
    },$("rs-output").value==="png"?"image/png":$("rs-output").value==="webp"?"image/webp":"image/jpeg",.94);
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
  ["rs-format","rs-resolution","rs-background","rs-scale","rs-x","rs-y","rs-rotate","rs-brightness","rs-contrast","rs-saturation","rs-lighting","rs-shadow","rs-title","rs-feature","rs-output"].forEach(function(id){$(id).addEventListener("input",function(){render(false);});});
  $("rs-download").addEventListener("click",function(){exportImage(false);});
  $("rs-download-detail").addEventListener("click",function(){exportImage(true);});
  $("rs-gallery").addEventListener("click",function(){if(!source){status("Upload a product photo first.");return;}var oldFormat=$("rs-format").value,oldBg=$("rs-background").value;var set=[["square","white"],["square","warm"],["square","cool"],["portrait","warm"],["landscape","dark"]];var i=0;function run(){if(i>=set.length){$("rs-format").value=oldFormat;$("rs-background").value=oldBg;render(false);status("Gallery exports triggered. Review each file before listing.");return;}$("rs-format").value=set[i][0];$("rs-background").value=set[i][1];i++;render(false);exportImage(false);setTimeout(run,500);}run();});
  $("rs-preset").addEventListener("change",applyPreset);
  window.addEventListener("beforeunload",function(){if(sourceUrl)URL.revokeObjectURL(sourceUrl);});
  render(false);
})();