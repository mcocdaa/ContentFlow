'use strict';
(() => {
  const canvas = document.querySelector('canvas'), c = canvas.getContext('2d', {alpha:false});
  const W=960,H=540, TAU=Math.PI*2;
  const ink='#243f48', deep='#163d43', coral='#e25e43', white='#fff9e8';
  const type='"Noto Sans CJK SC", sans-serif';
  const art={}, room=document.createElement('canvas');
  const cupDesk=411, cupX=658;
  let scenes, duration;
  const bound=(v,a=0,b=1)=>Math.max(a,Math.min(b,v));
  const mix=(a,b,t)=>a+(b-a)*t;
  const ease=t=>{t=bound(t); return t*t*(3-2*t)};
  function box(g,x,y,w,h,r,fill,stroke,line=2){
    g.beginPath();g.roundRect(x,y,w,h,Math.max(0,Math.min(r,w/2,h/2)));
    if(fill){g.fillStyle=fill;g.fill()}if(stroke){g.strokeStyle=stroke;g.lineWidth=line;g.stroke()}
  }
  function line(g,points,stroke,width=2,close=false,fill){
    g.beginPath();g.moveTo(...points[0]);for(const p of points.slice(1))g.lineTo(...p);
    if(close)g.closePath();if(fill){g.fillStyle=fill;g.fill()}if(stroke){g.strokeStyle=stroke;g.lineWidth=width;g.stroke()}
  }
  function oval(g,x,y,rx,ry,fill,stroke,width=2){
    g.beginPath();g.ellipse(x,y,rx,ry,0,0,TAU);if(fill){g.fillStyle=fill;g.fill()}if(stroke){g.strokeStyle=stroke;g.lineWidth=width;g.stroke()}
  }
  function label(g,str,x,y,size,fill,weight=700,align='left'){
    g.font=weight+' '+size+'px '+type;g.fillStyle=fill;g.textAlign=align;g.textBaseline='middle';g.fillText(str,x,y);
  }
  function gradient(g,x,y,x1,y1,...colors){
    const a=g.createLinearGradient(x,y,x1,y1);colors.forEach((s,i)=>a.addColorStop(i/(colors.length-1),s));return a;
  }
  function makeRoom(){
    room.width=2880;room.height=1280;const g=room.getContext('2d');g.scale(2,2);
    g.fillStyle=gradient(g,0,0,0,475,'#fff3ca','#fae7bf','#e6cba0');g.fillRect(0,0,1440,640);
    // Glazed tile wall, stone footing and afternoon window stripes.
    const glazes=['#a4d9c6','#a4d5c3','#a8d8c7','#a3d2c1','#a0d4be'];
    for(let row=0;row<7;row++)for(let i=-1;i<30;i++){
      const x=i*54+(row%2)*27,y=95+row*31;
      box(g,x,y,53,30,2,glazes[(i+row*3+10)%glazes.length]);
      g.fillStyle='#d8e8cc';g.fillRect(x+2,y+1,49,1);
    }
    box(g,0,93,1440,5,0,'#477c79');box(g,0,89,1440,4,0,'#f8fcdb');
    box(g,0,303,1440,8,0,'#3c7374');
    g.fillStyle=gradient(g,0,310,0,501,'#92b7ad','#729d9b');g.fillRect(0,311,1440,175);
    g.fillStyle='#e9d4ad';g.fillRect(0,450,1440,190);g.strokeStyle='#bda68b';g.lineWidth=1;
    for(let i=-7;i<25;i++){g.beginPath();g.moveTo(500+(i*81),450);g.lineTo(500+i*136,640);g.stroke()}
    for(const y of [463,483,519,567,632]){g.beginPath();g.moveTo(0,y);g.lineTo(1440,y);g.stroke()}
    // Left shop window with painted outside silhouettes.
    box(g,10,20,176,230,3,'#367c7c',ink,2);box(g,16,25,164,208,0,gradient(g,16,25,169,220,'#9ddfdd','#ebedcb'));
    [[25,144,21,90],[46,121,31,111],[78,160,25,74],[127,132,25,101],[150,113,24,121]].forEach(([x,y,w,h])=>box(g,x,y,w,h,0,'#9cbcb1'));
    for(const x of [17,72,127,179])box(g,x,23,3,211,0,'#3c7676');
    box(g,16,122,164,3,0,'#3c7676');box(g,4,234,185,8,1,'#f9d5a8',ink,1.4);
    box(g,205,26,281,56,6,'#ebb788');box(g,201,23,282,55,6,'#faefd0',ink,2.1);
    g.save();g.translate(224,50);oval(g,0,0,14,14,'#4f9b93');g.strokeStyle=white;g.lineWidth=2;
    for(const a of [-3,3]){g.beginPath();g.moveTo(-9,a);g.quadraticCurveTo(-4,a-4,1,a);g.quadraticCurveTo(6,a+4,10,a);g.stroke()}g.restore();
    label(g,'白 浪 洗 衣 房',251,48,22,ink,900);
    label(g,'COIN  LAUNDRY',811,47,13,'#658f80',800);box(g,799,59,111,1,0,'#719886');
    // Painted maintenance notices and laundry products on a wood shelf.
    for(const [x,n] of [[506,0],[550,1]]){
      g.save();g.translate(x,38+n*4);g.rotate((n?1:-1)*.035);box(g,0,0,32,43,1,'#fffbe8','#b1a280',1);
      box(g,8,-2,16,4,0,'#e9c485');oval(g,16,12,6,6,null,n?'#db785a':'#55867e',1.5);
      for(let i=0;i<3;i++)box(g,6,24+i*4,20-i*3,1,0,'#a3997a');g.restore();
    }
    for(let k=0;k<2;k++){
      const x=988+k*61,y=122+k*3;box(g,x+8,y-19,13,19,3,'#d8e7cf',ink,1.3);
      box(g,x+5,y-20,19,7,2,k?'#db713e':'#f0b146',ink,1.1);
      box(g,x,y,37,48,7,k?'#f9d98d':'#e59d86',ink,1.6);box(g,x+3,y+17,31,17,2,'#fff5d9');label(g,k?'香':'净',x+18,y+24,10,ink,800,'center');
    }
    box(g,963,171,139,7,2,'#a96f51',ink,1.9);
    // Foregrounded light bands are deliberately narrow so appliances stay legible.
    for(const x of [24,87,151])line(g,[[x,242],[x+31,242],[x+270,450],[x+237,450]],null,0,true,'rgba(255,248,192,.25)');
    box(g,0,452,1440,4,0,'#698c83');
  }
  function cloth(g,x,y,angle,size,color){
    g.save();g.translate(x,y);g.rotate(angle);g.scale(size,size);
    const p=new Path2D('M-24,-15 Q-10,-23 1,-12 Q14,-16 22,-5 L16,2 L22,14 Q9,19 1,14 L-5,17 L-20,10 L-16,0 Z');
    g.fillStyle=color;g.fill(p);g.strokeStyle='#486874';g.lineWidth=1.7;g.stroke(p);
    g.beginPath();g.moveTo(-13,2);g.quadraticCurveTo(-2,-7,8,-4);g.moveTo(-4,9);g.quadraticCurveTo(3,5,11,9);g.lineWidth=1.3;g.stroke();g.restore();
  }
  function washer(x,id,t){
    const g=c,y=135,w=284,h=285,run=id==='04';
    const sh=run?Math.sin(t*22)*.52:0;
    g.save();g.translate(x+sh,y);box(g,5,5,w,h,12,'#547777');box(g,0,0,w,h,12,gradient(g,0,0,w,h,'#fcf7df','#deeae0','#bccfc3'),ink,2.5);
    box(g,5,4,w-10,4,2,'#fffdec');box(g,6,h-18,w-12,10,3,'#baccc0');
    box(g,0,9,w,43,2,'#edf1d9',ink,1.25);
    box(g,7,13,61,34,4,run?'#d76b4f':'#5d9991',ink,1.3);
    label(g,id,37,29,27,white,900,'center');box(g,77,18,51,17,2,'#d2dccc','#697d74',1.2);
    box(g,84,21,36,3,1,'#829a90');box(g,142,14,72,30,4,'#264a4b',ink,1.7);
    if(run){label(g,'剩余',178,20,7.1,'#d8edc2',800,'center');label(g,'01:00',178,33,16,'#ffdd81',900,'center')}else{label(g,'END',178,29,20,'#b7f3bc',800,'center')}
    oval(g,234,30,8,8,'#f6eaca',ink,1.2);line(g,[[234,25],[236,28]],'#657a76',1.5);
    oval(g,259,28,3,3,run?'#fdac65':'#a7cd90');
    for(let k=0;k<4;k++)box(g,76+k*12,39,8,2,0,'#9aac9c');
    const dx=140,dy=165,r=86;
    oval(g,dx,dy+1,r+18,r+18,'#99ab9e',ink,2.5);
    oval(g,dx,dy,r+13,r+13,'#e5e9d8',ink,1.2);oval(g,dx,dy,r+5,r+5,'#5c8282',ink,1.8);
    g.save();g.beginPath();g.arc(dx,dy,r,0,TAU);g.clip();g.translate(dx,dy);
    const bath=gradient(g,-20,-83,10,89,'#48757c','#8ec7c0','#dae5c3');
    oval(g,0,0,r,r,bath);
    if(run){
      const rot=t*1.6;g.save();g.rotate(rot);
      for(let i=0;i<13;i++){const a=i*TAU/13;oval(g,Math.cos(a)*75,Math.sin(a)*75,2,2,'#a6c9bc')}
      for(let k=0;k<3;k++){
        const a=k*TAU/3-.25,rad=47+6*Math.sin(t*1.2+k);
        cloth(g,Math.cos(a)*rad,Math.sin(a)*rad,a+t*.3,1.32,['#f1b58c','#e3d9ab','#759bb4'][k]);
      }g.restore();
      g.fillStyle='rgba(225,246,220,.34)';g.beginPath();g.moveTo(-90,39);
      for(let i=0;i<=18;i++)g.lineTo(-90+i*10,38+Math.sin(i*.8+t*3)*4);g.lineTo(90,90);g.lineTo(-90,90);g.fill();
      for(let i=0;i<8;i++){const a=t*.75+i*1.79;oval(g,Math.sin(a*1.17)*66,30+Math.cos(a)*32,2+i%3,2+i%3,null,'rgba(237,255,239,.64)',.8)}
    }else{
      for(let i=0;i<16;i++){const a=i*TAU/16;oval(g,Math.cos(a)*70,Math.sin(a)*70,2.1,2.1,'#9bbdb3')}
      cloth(g,-17,57,-.13,1.15,'#b6c5a6');
    }
    g.globalAlpha=.26;line(g,[[-107,-26],[-24,-100],[4,-100],[-85,-10]],null,0,true,'#fffbe2');
    line(g,[[-76,18],[30,-88],[39,-86],[-72,28]],null,0,true,'#fffbe2');g.restore();
    box(g,dx+r-2,dy-20,13,39,5,'#e2e8ce',ink,1.5);
    box(g,16,h-33,32,12,2,'#dce6d6','#809188',.8);for(let i=0;i<4;i++)box(g,18+i*7,h-29,4,1,0,'#81978a');
    g.restore();
  }
  function egg(x,y,s=1){
    c.save();c.translate(x,y);c.rotate(-.27);oval(c,0,0,10*s,13*s,gradient(c,-8*s,-13*s,8*s,13*s,'#ffe2a8','#d7a15b','#af754a'),ink,1.2*s);
    oval(c,-2*s,-5*s,2*s,3*s,'#ffeece');c.restore();
  }
  function sock(t){
    const a=t*.8,x=730+Math.cos(a)*35,y=300+Math.sin(a)*46;
    c.save();c.beginPath();c.arc(730,300,85,0,TAU);c.clip();c.translate(x,y);c.rotate(Math.sin(a)*1.05);c.scale(1.08,1.08);
    const p=new Path2D('M-9,-23 L9,-23 L8,3 Q9,11 0,15 L-12,22 Q-24,25 -26,16 Q-26,11 -17,7 L-9,4 Z');
    c.fillStyle='#ffc744';c.fill(p);c.strokeStyle=ink;c.lineWidth=1.4;c.stroke(p);
    box(c,-9,-22,18,5,0,'#fff0a5');line(c,[[-9,-14],[8,-14]],'#d28e35',1.4);c.restore();
  }
  function furniture(){
    // Table legs and laminated counter shared by the cup and the numbered basket.
    for(const x of [448,846]){box(c,x,414,10,99,2,'#518983',ink,1.5);box(c,x+8,411,4,98,0,'#81ada0')}
    line(c,[[424,404],[854,404],[875,412],[439,412]],ink,1.8,true,'#edbd88');box(c,439,412,436,9,2,'#cc916d',ink,1.3);
  }
  function basket(x,y,t){
    const shake=Math.sin(t*2.2)*.18;c.save();c.translate(x,y+shake);
    line(c,[[-49,-24],[-42,4],[43,4],[49,-24]],ink,2,true,'#6eaaa4');
    for(let i=0;i<10;i++)line(c,[[-39+i*8.2,-19],[-35+i*7.6,-1]],'#a8d5c2',2);
    box(c,-51,-28,102,8,3,'#b7ded0',ink,1.5);
    c.strokeStyle=ink;c.lineWidth=2.7;c.beginPath();c.moveTo(-40,-25);c.quadraticCurveTo(-11,-55,29,-26);c.stroke();
    box(c,6,-21,28,18,2,'#fff0cf',ink,1.1);label(c,'03',20,-12,13,ink,900,'center');c.restore();
  }
  function cup(x,y,t){
    const empty=bound((t-38)/7), open=ease((t-22)/7);
    c.save();c.translate(x,y);
    oval(c,1,1,29,3.5,'rgba(60,59,48,.22)');
    line(c,[[-28,-34],[-20,0],[18,0],[29,-34]],ink,1.8,true,'#f9dec1');
    line(c,[[-26,-29],[-23,-17],[23,-17],[27,-29]],null,0,true,'#e5684c');
    line(c,[[-23,-17],[-21,-8],[20,-8],[23,-17]],null,0,true,'#f4b55e');
    label(c,'红烧',0,-21.5,8,white,900,'center');
    oval(c,0,-34,29,7,'#fff1cf',ink,1.2);
    oval(c,0,-34,24,4.6,empty>.92?'#d2a272':'#d58045');
    if(empty<.9){c.strokeStyle='#ffdc7a';c.lineWidth=1.3;for(let i=0;i<3;i++){
      c.beginPath();c.moveTo(-18,-36+i*1.6);for(let j=0;j<6;j++)c.quadraticCurveTo(-15+j*6,-39+i*1.6,-12+j*6,-35+i*1.6);c.stroke();}}
    if(open<.995){
      c.save();c.translate(-24,-37);c.rotate(-open*.85);
      oval(c,24,0,27,5.5,'#f3845c',ink,1.2);line(c,[[2,0],[28,-2],[39,0]],'#ffdca4',1.5);
      c.restore();
    }
    if(t>1&&t<46){
      c.save();c.beginPath();c.rect(-52,-104,102,66);c.clip();
      for(let i=0;i<5;i++){const phase=((t*.46+i/5)%1),xx=-16+i*7+Math.sin(t*2+i)*2;
        c.strokeStyle='rgba(255,255,240,'+(.72*Math.sin(phase*Math.PI)*(1-empty))+')';c.lineWidth=1.7;
        c.beginPath();c.moveTo(xx,-38-phase*43);c.bezierCurveTo(xx+12,-44-phase*45,xx-11,-48-phase*45,xx+2,-55-phase*45);c.stroke();}
      c.restore();
    }
    // A pair of chopsticks separates at the audible snap.
    const snap=ease((t-39)/.3);c.save();c.translate(12,-36-(t>31&&t<41?Math.sin(Math.PI*bound((t-31)/10))*12:0));
    c.rotate(-.45+snap*.18);line(c,[[0,0],[27,-11]],'#8a5239',2);
    line(c,[[1,1],[28+snap*6,-9+snap*7]],'#9f6443',1.9);c.restore();c.restore();
  }
  function stopWatch(x,y,t,face=false){
    const elapsed=t<11?0:t<33?Math.min(180,(t-11)*180/22):180;
    const fmt=s=>Math.floor(s/60).toString().padStart(2,'0')+':'+(Math.floor(s)%60).toString().padStart(2,'0');
    c.save();c.translate(x,y);c.rotate(face?-.08:-.13);const k=face?1.05:.54;c.scale(k,k);
    box(c,-37,-55,74,108,9,'#29484a',ink,2);box(c,-32,-49,64,94,6,'#f7eac6');box(c,-9,-48,18,3,1.5,ink);
    label(c,'双秒表',0,-36,8,ink,900,'center');
    for(let i=0;i<2;i++){
      const y=-25+i*30;box(c,-26,y,52,26,3,i?'#f3be8d':'#99cabe');label(c,i?'泡面':'洗衣机',-21,y+6,5.8,ink,700);
      label(c,fmt(elapsed),0,y+17,12,ink,900,'center');
    }
    box(c,-9,40,18,1.7,1,'#94a198');c.restore();
  }
  function folded(x,y,t){
    c.save();c.translate(x,y+Math.sin(t*4)*1.4);
    for(const [i,color] of ['#9ab7b3','#e8af95','#f4eed6'].entries()){
      box(c,-33+i*2,-i*7,65-i*2,10,4,color,ink,1.4);
      line(c,[[-26,-i*7+4],[12,-i*7+4],[22,-i*7+2]],i===2?'#bdc9b8':'#9d9b87',1);
    }
    const hood=new Path2D('M-20,-15 L-21,-22 Q-14,-33 -4,-34 Q8,-36 17,-25 L21,-18 L17,-13 L29,-8 L31,0 L10,0 L2,-5 L-11,-5 L-25,-8 Z');
    c.fillStyle='#fff9e7';c.fill(hood);c.strokeStyle=ink;c.lineWidth=1.5;c.stroke(hood);
    line(c,[[-11,-25],[-4,-28],[5,-28],[11,-24],[8,-20],[-1,-18],[-11,-22]],'#929c94',1.4,true,'#c3cbc1');
    line(c,[[-16,-16],[-6,-10],[1,-11]],'#b1bcb0',1.2);line(c,[[5,-18],[7,-8],[10,-7]],ink,1);line(c,[[-1,-17],[-3,-10]],ink,1);c.restore();
  }
  const heads={fish:[.51,.14],fishPoint:[.42,.16],cat:[.52,.166],catTablet:[.49,.215],haku:[.39,.225]};
  function person(id,x,y,height,theta=0,flip=false){
    const img=art[id], head=heads[id];const ww=height*img.width/img.height;
    c.save();c.translate(x,y);c.rotate(theta);if(flip)c.scale(-1,1);
    c.drawImage(img,-ww*head[0],-height*head[1],ww,height);c.restore();
  }
  function marks(x,y,t,side=1){
    c.save();c.translate(x,y);c.scale(side,1);
    for(let i=0;i<3;i++){
      const a=-.56+i*.38;const r=8+Math.sin(t*7)*1.4;
      line(c,[[Math.cos(a)*r,Math.sin(a)*r],[Math.cos(a)*(r+9+i),Math.sin(a)*(r+9+i)]],coral,2);
    }c.restore();
  }
  // Each shot chooses its own camera coverage, with an independent, slow follow-through.
  const cams={
    bet:[[0,720,258,1.54],[3.7,638,219,1.77],[7.5,816,228,1.46]],
    clock:[[0,853,251,1.76],[3.5,656,318,2.05],[7,693,229,1.52]],
    steam:[[0,658,351,2.57],[3.8,544,207,2.35],[7.5,687,281,1.71]],
    finish:[[0,865,231,1.9],[3.8,746,241,1.93],[7.3,680,328,2.09]],
    encore:[[0,664,326,2.09],[3.5,802,251,1.54],[6.7,561,222,2.06]],
    suspect:[[0,729,301,2.78],[4,892,213,1.91],[8,733,263,1.52]],
    turn:[[0,510,236,1.5],[4.2,551,233,1.8]],
    reveal:[[0,507,311,1.83],[3.45,625,247,1.12],[6.5,712,230,1.34]],
    tag:[[0,702,228,1.45],[3.9,536,236,1.59]]
  };
  function camera(scene,local){
    const list=cams[scene.shot];let n=0;while(n+1<list.length && local>=list[n+1][0])n++;
    const [at,x,y,k]=list[n],since=local-at, span=(list[n+1]?.[0]??scene.end-scene.start)-at;
    const drift=ease(since/span),reverse=(n%2?1:-1);
    let zoom=k+(n%2?-.035:.045)*drift, cx=x+reverse*(drift-.5)*6,cy=y+2*drift;
    if(scene.shot==='reveal'&&n===1){const pull=ease(since/1.65);zoom=mix(1.45,1.02,pull);cx=mix(673,613,pull);cy=mix(260,245,pull)}
    return [cx,cy,zoom];
  }
  function stage(t,scene,local,active){
    const [cx,cy,z]=camera(scene,local);c.save();c.translate(W/2,H/2);c.scale(z,z);c.translate(-cx,-cy);
    c.drawImage(room,0,0,1440,640);washer(230,'03',t);washer(590,'04',t);sock(t);
    const breathe=Math.sin(t*2.15),voice=(name)=>active?.speaker===name?Math.sin(t*15)*.012:0;
    let fx=545+Math.sin(t*.9)*1.4,fy=172+breathe*1.5,cxActor=915+Math.sin(t*.9+2)*1.3,cyActor=171+Math.sin(t*2.2+1)*1.5;
    const bent=scene.shot==='steam'?Math.sin(Math.PI*bound(local/9)):0;
    fx+=bent*24;fy+=bent*26;
    if(scene.shot==='bet'&&local<3.7)fx-=50;
    if(scene.shot==='turn'||scene.shot==='tag'){fx+=38;cxActor+=5;}
    if(scene.shot==='reveal'){fx=535+Math.sin(t*.9);cxActor+=5;}
    const hakuEnter=ease((t-65)/4.2), hx=mix(100,429,hakuEnter)+Math.sin(t*.9)*.85, hy=148+Math.sin(t*3)*1.6;
    if(t>=65){person('haku',hx,hy,361,voice('弱音')-.012);folded(hx-22,hy+92,t);}
    const raised=(scene.shot==='bet'&&local<3.7)||(scene.shot==='clock'&&local>6.5)||(scene.shot==='finish'&&local>=3.8&&local<7.3)||(scene.shot==='suspect'&&local>=4);
    person(raised?'fishPoint':'fish',fx,fy,raised?425:475,Math.sin(t*1.3)*.009+voice('大肥鱼')+(bent*.14),raised);
    const tablet=(scene.shot==='clock'&&local<4.6)||scene.shot==='finish'||(scene.shot==='reveal'&&local>6.5);
    const points=scene.shot==='suspect'&&local>3.7||scene.shot==='tag'&&local<3.9;
    if(points){
      // Camera-facing bust stays behind the joining table. Frame the top half for reverse shots.
      person('cat',cxActor,cyActor,503,Math.sin(t)*.01+voice('猫娘'));
    }else if(tablet){
      person('catTablet',cxActor,cyActor,351,Math.sin(t*1.3)*.013+voice('猫娘'));
    }else{person('cat',cxActor,cyActor,504,Math.sin(t*1.3)*.012+voice('猫娘'));}
    if(scene.shot==='clock'&&local<4.8)stopWatch(cxActor-40,cyActor+72,t,true);
    furniture();basket(514,404,t);cup(cupX,cupDesk,t);stopWatch(802,394,t);
    const toss=ease((t-86.6)/1.15);
    egg(mix(708,hx+6,toss),mix(399,hy+82,toss)-Math.sin(toss*Math.PI)*78);
    if(scene.shot==='bet'&&local<2.6)marks(595,155,t);
    if(scene.shot==='finish'&&local>3.8&&local<6.7)marks(577,147,t);
    if(scene.shot==='suspect'&&local>3.7&&local<6)marks(939,133,t);
    if(scene.shot==='tag'&&local>4.8&&local<7.5)marks(hx+46,hy-7,t);
    c.restore();
  }
  function subtitle(active){
    if(!active)return;
    const swatches={'大肥鱼':'#bce7fa','猫娘':'#e3c6ff','弱音':'#f9ce9b'};
    const color=swatches[active.speaker]||white;
    c.save();const fontSize=23;c.font='800 '+fontSize+'px '+type;
    const textW=c.measureText(active.text).width;const nameW=active.speaker.length*13+11;
    const w=textW+nameW+47,h=41,x=(W-w)/2,y=477;
    box(c,x,y+2,w,h,10,'rgba(15,38,44,.28)');box(c,x,y,w,h,10,'rgba(27,53,61,.94)','#d1d8c3',.85);
    label(c,active.speaker,x+19,y+20,13,color,800);box(c,x+nameW+16,y+12,1,17,.5,'#799794');
    label(c,active.text,x+nameW+26,y+20,fontSize,'#fff8e6',800);c.restore();
  }
  function draw(time){
    const t=Math.min(duration-1/6000,Math.max(0,time));
    const scene=scenes.find(row=>t>=row.start&&t<row.end)||scenes[scenes.length-1];
    const active=scene.lines.find(row=>t>=row.start&&t<row.end);
    c.setTransform(2,0,0,2,0,0);c.fillStyle='#f9e2bd';c.fillRect(0,0,W,H);
    c.lineJoin='round';c.lineCap='round';c.imageSmoothingEnabled=true;c.imageSmoothingQuality='high';stage(t,scene,t-scene.start,active);subtitle(active);
  }
  function loadArt(id,file){
    return new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>{art[id]=img;resolve()};img.onerror=()=>reject(new Error('图片载入失败 '+file));img.src='art/'+file+'.png';});
  }
  const isExport=new URLSearchParams(location.search).has('export');
  if(isExport)document.documentElement.className='export';
  window.story={sound:null};
  window.motionCardsReady=(async()=>{
    const localPreview=location.protocol==='file:'&&!isExport;
    const data=localPreview?window.laundryTimeline:await fetch('../timeline.json').then(r=>{if(!r.ok)throw Error('缺少台词表');return r.json()});
    scenes=data.scenes;duration=data.duration;
    await Promise.all([loadArt('fish','fish'),loadArt('fishPoint','fish-point'),loadArt('cat','cat'),loadArt('catTablet','cat-tablet'),loadArt('haku','haku'),document.fonts.ready]);
    makeRoom();window.motionCards={draw,duration};draw(0);
    if(!isExport){
      let playing=false,pos=0,mark=0;const play=document.querySelector('button'),seek=document.querySelector('input'),out=document.querySelector('output');
      play.disabled=false;seek.max=duration;
      function update(time){pos=bound(time,0,duration);draw(pos);seek.value=pos;out.value=Math.floor(pos/60)+':'+String(Math.floor(pos%60)).padStart(2,'0')}
      function frame(now){if(!playing)return;update((now-mark)/1000);if(pos>=duration){playing=false;play.textContent='重播'}else requestAnimationFrame(frame)}
      play.onclick=()=>{playing=!playing;if(playing){if(pos>=duration)pos=0;mark=performance.now()-pos*1000;requestAnimationFrame(frame)}play.textContent=playing?'暂停':'播放'};
      seek.oninput=()=>{update(Number(seek.value));if(playing)mark=performance.now()-pos*1000};
    }
  })();
})();
