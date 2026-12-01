'use strict';
(() => {
  const canvas = document.querySelector('canvas');
  const c = canvas.getContext('2d', {alpha:false});
  const ink='#1b3a43', cream='#fff4d4', orange='#ee6b47', jade='#8dc9b6', blue='#426e83';
  const font='"Noto Sans CJK SC",sans-serif';
  const art={};
  const artPath='../../031_trio_laundry_last_minute/design/art/';
  const limit = (x, lo=0, hi=1) => Math.max(lo, Math.min(hi,x));
  const fract = x => x-Math.floor(x);
  const seed = i => fract(Math.sin(i*45.17+8.35)*41258.73);
  const lerp=(a,b,p)=>a+(b-a)*p;
  function rect(x,y,w,h,color) {c.fillStyle=color;c.fillRect(x,y,w,h);}
  function line(x,y,X,Y,color,w=1) {c.beginPath();c.moveTo(x,y);c.lineTo(X,Y);c.strokeStyle=color;c.lineWidth=w;c.stroke();}
  function poly(p,color,edge,w=1) {
    c.beginPath();c.moveTo(p[0],p[1]);for(let i=2;i<p.length;i+=2)c.lineTo(p[i],p[i+1]);
    c.closePath();if(color){c.fillStyle=color;c.fill();}if(edge){c.strokeStyle=edge;c.lineWidth=w;c.stroke();}
  }
  function ellipse(x,y,rx,ry,fill,edge,w=1,angle=0) {
    c.beginPath();c.ellipse(x,y,rx,ry,angle,0,Math.PI*2);c.fillStyle=fill;c.fill();
    if(edge){c.strokeStyle=edge;c.lineWidth=w;c.stroke();}
  }
  function label(text,x,y,size,color=ink,weight=800,align='left'){
    c.font=weight+' '+size+'px '+font;c.textAlign=align;c.textBaseline='alphabetic';c.fillStyle=color;c.fillText(text,x,y);
  }
  function placed(x,y,scale,angle,draw){
    c.save();c.translate(x,y);c.rotate(angle);c.scale(scale,scale);draw();c.restore();
  }
  function clip(x,y,w,h,body){c.save();c.beginPath();c.rect(x,y,w,h);c.clip();body();c.restore();}
  function poster(w,h) {
    rect(0,0,w,h,'#65a2aa');
    poly([0,h*.69,w*.2,h*.41,w*.35,h*.55,w*.56,h*.25,w*.78,h*.47,w,h*.30,w,h,0,h],'#93bdba');
    for(let i=0;i<32;i++){const x=seed(i+33)*w;const y=(.36+.29*seed(i+15))*h;
      rect(x,y,w*.029,h-y,'#628e96');rect(x+w*.006,y-h*.02,w*.006,h*.08,'#628e96');}
    for(let i=0;i<10;i++){
      const x=(i-0.2)*w/9,y=h*(.49+.14*seed(i+63)),bw=w*(.10+.02*seed(i+345)),bh=h-y;
      rect(x,y,bw,bh,i%2?'#537a81':'#60888b');poly([x-5,y,x+bw*.4,y-bw*.32,x+bw+4,y],i%2?'#3f626c':'#4a7079');
      for(let row=0;row<4;row++)for(let col=0;col<3;col++){
        rect(x+bw*(.12+.28*col),y+bh*(.08+.23*row),bw*.13,bh*.10,(i+row+col)%3===0?'#f7d582':'#85a9a5');}
    }
    poly([0,h*.77,w*.48,h*.70,w,h*.79,w,h,0,h],'#375f6b');
    for(let i=0;i<23;i++){const x=seed(i+340)*w,y=(.81+.18*seed(i+624))*h;
      line(x,y,x+(5+seed(i)*29)*w/720,y,i%3?'#658c93':'#dad0a3',1.5);}
    c.beginPath();c.moveTo(0,h*.27);c.quadraticCurveTo(w*.40,h*.55,w,h*.16);c.strokeStyle='#456a70';c.lineWidth=2.5;c.stroke();
    const bx=w*.22;
    rect(bx,h*.26,4,h*.54,'#3f5961');line(bx,h*.33,bx+w*.048,h*.32,'#3f5961',3);
    ellipse(bx+w*.048,h*.326,w*.012,2.5,'#f5da99');
  }
  function rain(x,y,w,h,t,mode=0){
    clip(x,y,w,h,()=>{
      c.save();c.translate(x,y);poster(w,h);
      if(mode===2){c.globalAlpha=.16+.07*Math.sin(t*4);rect(0,0,w,h,'#283950');c.globalAlpha=1;}
      const speed=mode===1?0.78:1;
      for(let i=0;i<78;i++){
        const z=.38+seed(i+91)*.62;
        const xx=fract(seed(i+31)-t*(.019+.035*z)*speed)*w;
        const yy=fract(seed(i+79)+t*(.49+.62*z)*speed)*h;
        const len=h*(.025+.042*z);
        line(xx,yy,xx-len*(mode===1?.91:.36),yy+len,i%3?'#b9d6d3':'#dbe4d9',Math.max(.7,h/320*z));
      }
      for(let i=0;i<10;i++){
        const q=fract(t*.9+seed(i+34));c.globalAlpha=(1-q)*.8;
        c.beginPath();c.ellipse(seed(i+57)*w,(.85+seed(i+41)*.15)*h,(1+q*8)*w/480,(1+q*1.9)*h/224,0,0,Math.PI*2);c.strokeStyle='#d9e6dc';c.lineWidth=1;c.stroke();
      }
      c.restore();
    });
  }
  function room(t){
    rect(0,0,960,540,'#c4dbca');rect(0,0,960,24,'#557d70');
    for(let i=0;i<16;i++){let x=i*65-10;line(x,24,x,394,'#adcec0',2);}
    poly([0,24,310,24,136,399,0,399],'#dbe4cc');
    poly([701,24,960,24,960,330,928,400,548,400],'#b6d4bc');
    for(let y=62;y<383;y+=47)line(0,y,960,y,'#a5c5b5',1);
    rect(0,382,960,158,'#ca9e78');rect(0,379,960,6,'#89776a');
    for(let i=0;i<12;i++){const xx=(i-2)*110;line(480+(xx-480)*.64,382,xx,540,'#b18b70',1);}
    for(let j=1;j<5;j++)line(0,383+j*j*9.5,960,383+j*j*9.5,'#b18b70',1);
    for(const x of [45,844]){
      rect(x+3,61,64,178,'#86a79b');rect(x,57,64,178,'#d69b62');
      for(let i=0;i<8;i++)rect(x+3+i*8,61,3,169,'#997454');
    }
    for(const x of [69,869]){line(x,0,x,24,ink,2);poly([x-24,41,x-9,24,x+9,24,x+24,41],'#456e69');ellipse(x,42,23,3,'#fbedb4');}
    const sx=295, sy=43, sw=370, sh=176;
    rect(sx+5,sy+5,sw,sh,'#87aa9d');rect(sx,sy,sw,sh,'#f1e9c8');
    rain(sx+9,sy+8,sw-18,sh-17,t);rect(sx-6,sy-5,sw+12,7,ink);rect(sx-5,sy+sh-2,sw+10,5,ink);
    label('放 映',678,190,12,'#507065',700);
  }
  function sprite(name,x,y,height,angle=0){
    const im=art[name];placed(x,y,1,angle,()=>{
      const width=height*im.naturalWidth/im.naturalHeight;c.drawImage(im,-width/2,0,width,height);
    });
  }
  function desk(){
    poly([91,365,867,365,916,395,48,395],'#f4ce94',ink,3);
    rect(51,395,862,104,'#c99563');rect(51,394,862,8,'#aa7955');
    for(let x=66;x<913;x+=26)line(x,408,x,494,'#b9875f',1);
    rect(82,486,802,8,'#875f49');
  }
  function rice(t){
    const a=Math.sin(t*4.2);
    placed(0,0,1,a*.075,()=>{
      ellipse(1,2,82,30,'#466877',ink,3);ellipse(0,-3,82,28,'#aac2ba',ink,2.2);
      ellipse(0,-4,69,21,'#698996','#e5e6cc',3);
      for(let i=0;i<70;i++){
        const ph=seed(i+19)*Math.PI*2, radius=Math.sqrt(seed(i+149));
        const xx=a*18+Math.cos(ph)*radius*43,yy=-4+Math.sin(ph)*radius*13+Math.sin(t*7+i)*1.6;
        ellipse(xx,yy,3.2+seed(i)*1.2,1.55,'#fff2cc','#cfbc91',.45,Math.sin(i+1)*.8);
      }
      c.beginPath();c.ellipse(0,-4,76,24,0,.22,2.71);c.strokeStyle='#f1f1d9';c.lineWidth=3;c.stroke();
    });
  }
  function cloth(t){
    const a=Math.sin(t*3.8), b=Math.sin(t*4.9+.4);
    placed(-4,-12,1,a*.08,()=>{
      const shape=[-68,-2,-38,-22+b*8,-4,-39+a*18,37,-38+b*10,66,-5+a*23,85,16+b*13,39,34+a*10,-5,18+b*7,-49,22];
      poly(shape,'#f17e53',ink,3);
      poly([-65,-3,-7,-35+a*16,9,-10,39,32+a*10,-5,16+b*7],'#f6b55d');
      poly([-5,-34+a*16,36,-36+b*10,65,-8+a*23,12,-8],'#df6749');
      line(-53,12,-3,8+b*7,'#ffe0a6',2);line(-4,-31+a*16,39,30+a*10,'#b85c4b',2);
      line(39,31+a*10,80,16+b*13,'#b85c4b',2);
    });
  }
  function steel(t){
    const a=Math.sin(t*5.4);
    placed(0,-8,1,a*.055,()=>{
      const p=[-69,-39,-34,-40-a*12,0,-33+a*8,59,-44,72,23,23,29-a*10,-15,23+a*12,-60,34];
      poly(p,'#9facb7',ink,3);
      poly([-66,-36,-35,-37-a*12,-11,19+a*10,-58,30],'#c8d6d0');
      poly([-29,-36-a*11,-15,-34-a*5,9,23,0,23],'#eef0db');
      poly([13,-33,27,-35,54,25,42,26],'#d8e6dd');
      line(-59,30,-17,21+a*12,'#728795',2);ellipse(-57,-27,2.5,2.5,'#718895');
    });
  }
  const props=[rice,cloth,steel], elements=['急雨','阵风','闷雷'], names=['米粒 × 铁盘','折伞布','薄铁皮'];
  function microphone(x,y,scale){
    placed(x,y,scale,-.18,()=>{
      line(0,3,0,59,ink,3);line(-15,61,15,61,ink,4);
      c.fillStyle='#334c50';c.beginPath();c.roundRect(-8,-31,16,37,8);c.fill();
      for(let yy=-26;yy<-1;yy+=5)line(-5,yy,5,yy,'#85a7a6',1);
      c.beginPath();c.arc(0,-5,13,0,Math.PI);c.strokeStyle='#49595a';c.lineWidth=3;c.stroke();
    });
  }
  function studio(t,finale=false){
    room(t);
    sprite('fishPoint',229+Math.sin(t*1.1)*3,158+Math.sin(t*3)*1.9,355,Math.sin(t*1.8)*.026);
    sprite('cat',506+Math.sin(t*.9)*4,175+Math.sin(t*2.8)*2.2,345,Math.sin(t*1.6)*.022);
    sprite('haku',743+Math.sin(t*1.3)*3,164+Math.sin(t*3.1)*1.8,343,Math.sin(t*1.5)*.026);
    desk();
    for(let i=0;i<3;i++){
      const x=[231,491,738][i];
      if(finale){placed(x,365,.80,0,()=>props[i](t+i));
        const ww=[119,90,90][i];rect(x-ww/2,405,ww,25,'#faf0cc');label(names[i],x,424,15,ink,800,'center');}
      else {poly([x-70,370,x-51,339,x-13,333,x+7,322,x+40,334,x+65,366,x+51,372],['#547e7e','#b17468','#62898e'][i],ink,2);}
    }
    microphone(351,360,.64);
  }
  function projector(t,which){
    rect(0,0,960,540,'#203643');
    for(let i=0;i<8;i++){rect(i*134,0,2,540,'#2b424c');}
    rect(108,47,744,363,'#142a33');rect(101,42,746,360,'#f4e7c5');
    rain(109,50,730,344,t,which);rect(91,36,765,9,'#93a99d');
    rect(88,399,769,9,'#b5baaa');
    rect(119,65,112,32,'#24414c');ellipse(133,81,4,4,'#f6ab7a');
    label('第'+['一','二','三'][which]+'声',145,89,18,cream);
    const left=82+(which*237);
    rect(95,424,765,4,'#45616a');rect(left+13,424,230,4,'#ebb56a');
    for(let i=0;i<3;i++){ellipse(100+i*238,426,4,4,i<=which?'#f1bf79':'#66818b');}
    for(let i=0;i<6;i++){const x=i*194+10;ellipse(x,572,87,80,'#122831');}
  }
  function black(t){
    rect(0,0,960,540,'#172e38');const fade=limit(t/1.7);
    c.globalAlpha=.40+fade*.58;
    for(let i=0;i<92;i++){
      const x=193+i*6.3, envelope=Math.sin(i/91*Math.PI);
      const amp=(4+36*envelope)*(.42+Math.abs(Math.sin(i*.69+t*1.6)+.48*Math.sin(i*1.1-t*3.8))*.48);
      line(x,263-amp,x,263+amp,i%5===0?'#f7ba78':'#76bfb2',2);
    }
    c.globalAlpha=1;label('先听，别看。',480,188,44,cream,800,'center');
    for(let i=0;i<3;i++)ellipse(460+i*20,343,3,3,i===Math.floor(t*1.25)%3?'#f5be79':'#597874');
    rect(0,0,960,4,'#74a69a');
  }
  function closeup(t,which,elapsed){
    const bg=['#e8ba68','#e6a697','#a9c2bc'][which];rect(0,0,960,540,bg);
    for(let i=0;i<16;i++){let x=i*78-120;line(x,0,x-185,540,'#ffffff33',2);}
    const x=570;ellipse(x+38,343,213,30,'#384e4a25');
    const size=2.42+Math.sin(elapsed*.58)*.075;
    placed(x,261,size,-.08,()=>props[which](t));
    const tag=['第一声','第二声','第三声'][which];rect(62,64,106,36,ink);label(tag,78,90,21,cream);
    const who=['fishPoint','cat','haku'][which];
    ellipse(134,203,54,54,cream,ink,2);
    c.save();c.beginPath();c.arc(134,203,51,0,Math.PI*2);c.clip();
    sprite(who,134+(which===2?8:0),153,198,Math.sin(t*1.4)*.03);c.restore();
    label(elements[which],64,317,55,ink);
    label(names[which],66,364,34,ink);
    const action=['慢慢倾斜，让米粒滚过盘底','握住布角，往外轻轻一抖','捏住两边，让铁皮弯回去'][which];
    if(elapsed>3.2)label(action,438,406,21,ink,700);
    microphone(830,306,1.12);
  }
  function mix(t){
    room(t);
    rect(92,39,776,321,ink);rect(85,32,776,320,cream);rain(93,40,760,303,t);
    const clips=t-69;
    for(let i=0;i<3;i++){
      const x=260+i*219, on=clips>i*1.6;
      rect(x-101,368,202,77,on?cream:'#a5b7aa');rect(x-101,368,202,5,on?orange:'#879995');
      placed(x-49,410,.49,0,()=>props[i](t));label(elements[i],x+11,417,24,ink);
    }
  }
  function draw(t){
    c.setTransform(2,0,0,2,0,0);c.lineCap='round';c.lineJoin='round';
    if(t<8)black(t);
    else if(t<14)studio(t);
    else if(t<22)projector(t,0);
    else if(t<32)closeup(t,0,t-22);
    else if(t<40)projector(t,1);
    else if(t<50)closeup(t,1,t-40);
    else if(t<58)projector(t,2);
    else if(t<69)closeup(t,2,t-58);
    else if(t<81)mix(t);
    else studio(t,true);
  }
  const assets={fishPoint:artPath+'fish-point.png',cat:artPath+'cat.png',haku:artPath+'haku.png',pet:'../../025_whale_png_motion_lab/assets/whale-pet-front.png'};
  window.story={sound:null};
  function cover(width){
    canvas.width=width;canvas.height=1080;const w=width/2,h=540,narrow=w===720;
    c.setTransform(2,0,0,2,0,0);rect(0,0,w,h,'#f7cb77');
    for(let i=0;i<23;i++){const x=i*61+2;line(x,0,x-240,540,'#fadd98',3);}
    const X=narrow?600:756;
    poly([X-208,-40,w,0,w,540,X-170,540,X-297,290],'#65aeac'); 
    for(let i=0;i<23;i++){const x=X-264+i*22,y=seed(i+44)*480;line(x,y,x-14,y+29,'#bce4d7',2.5);}
    const cx=narrow?474:671,cy=narrow?91:63;
    const charH=narrow?421:463, charW=charH*art.pet.naturalWidth/art.pet.naturalHeight;
    c.drawImage(art.pet,cx-charW*.39,cy,charW,charH);
    placed(narrow?231:308,385,narrow?1.76:2.08,-.17,()=>rice(2));
    const grainX=narrow?262:366;
    for(let i=0;i<22;i++){const xx=grainX+Math.sin(i*1.27)*45+i*.9, yy=310-i*3+seed(i+22)*13;
      ellipse(xx,yy,4,2,'#fff6d8','#af9366',.8,i*.8);}
    placed(narrow?23:53,narrow?43:38,1,-.035,()=>{
      const W=narrow?386:492,H=narrow?188:210;
      poly([0,11,W-8,4,W+2,H-3,12,H+9],ink);
      poly([0,4,W-14,-3,W-5,H-12,12,H],cream,ink,3);
      label('半碗米',22,narrow?75:86,narrow?63:74,ink,900);
      label('能下暴雨？',19,narrow?158:180,narrow?70:87,'#d95539',900);
    });
    const mx=narrow?417:556;microphone(mx,427,.72);
  }
  window.motionCards={duration:90,draw};window.foleyCover=cover;
  window.motionCardsReady=Promise.all(Object.entries(assets).map(async ([key,src])=>{
    const image=new Image();image.src=src;await image.decode();art[key]=image;
  })).then(async()=>{
    await document.fonts.ready;draw(0);
    if(new URLSearchParams(location.search).has('export')){document.body.className='export';return;}
    const btn=document.querySelector('button'), seek=document.querySelector('input'), clock=document.querySelector('output');
    let playing=false,then=0,t=0;btn.disabled=false;
    function show(){draw(t);seek.value=t;clock.textContent=Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0');}
    function loop(now){if(!playing)return;t=Math.min(90,t+(now-then)/1000);then=now;show();if(t<90)requestAnimationFrame(loop);else{playing=false;btn.textContent='重播';}}
    btn.onclick=()=>{playing=!playing;btn.textContent=playing?'暂停':'播放';if(playing){if(t>=90)t=0;then=performance.now();requestAnimationFrame(loop);}};
    seek.oninput=()=>{t=Number(seek.value);then=performance.now();show();};
  });
})();
