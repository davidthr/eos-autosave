export function settingsPanel(box,b,submit) {
  const opts=b.care.options, form=document.createElement('form');
  const alias=b.alias||b.id;
  function line(tag,value){
    const el=document.createElement(tag);el.textContent=value;form.append(el);return el;
  }
  function field(name,title,lo,hi){
    const label=line('label',title+' '), input=document.createElement('input');
    input.name=name;
    if(typeof opts[name]==='boolean'){input.type='checkbox';input.checked=opts[name];}
    else {
      if(lo!==undefined){input.type='number';input.min=lo;input.max=hi;input.required=true;}
      input.value=opts[name];
    }
    label.append(input);
  }
  line('h3','Varðveisla og sannprófun');
  line('p','Dagleg SHA-256 prófun. Hreinsun varðveitir alltaf vernduð afrit og síðustu útgáfu hverrar skráar.');
  field('prune','Virkja sjálfvirka eyðingu');
  field('days','Geyma allar útgáfur í daga',1,3650);
  field('daily','Síðan eitt afrit á dag fram að þessum aldri (dagar)',1,36500);
  field('mirror','Aukaafrit á tengt NAS í /mirror');
  field('stale','Viðvörun eftir klst. án nýrra afrita (0 slekkur)',0,87600);
  field('free','Viðvörun þegar minna er laust en (%)',1,95);
  line('h3','Eos-makró → afrit');
  line('p','Virkjaðu OSC á borðinu og í stillingum þess. Í makrói á Eos skaltu nota Send_String eftir vistun og beina OSC á IP-tölu og UDP-port afritunarþjónsins.');
  line('code','/autosave/'+alias+'=1');
  line('h3','Áætlun → vistun á Eos');
  line('p','Prófaðu utan sýningar. Veldu aðeins makró sem vistar sýninguna og sendir eftir vistun með Send_String: /saved/'+alias+'=1. Ef staðfestingu vantar fellur afritun niður.');
  field('macro','Vistunarmakró fyrir vikuáætlun (0 slekkur)',0,99999);
  field('eosPort','OSC-inntak borðs',1024,65535);
  field('wait','Hámarksbið eftir staðfestingu (sek.)',5,300);
  line('h3','Svör til Companion');
  field('feedback','IP-tala Companion (autt slekkur)');
  field('feedbackPort','UDP-móttaka Companion',1024,65535);
  line('code','/autosave/status/'+alias);
  line('p','0 bíður · 1 afrita · 2 tókst · 3 villa · 4 viðvörun. Viðbótin /last gefur Unix-tíma síðustu heilu afritunar.');
  const error=line('p','');error.setAttribute('role','alert');
  const button=line('button','Vista');button.className='primary';button.type='submit';
  form.onsubmit=async ev=>{
    ev.preventDefault();
    const d={action:'settings'};
    for(const el of form.elements)if(el.name)d[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?el.valueAsNumber:el.value.trim();
    if(d.daily<d.days){error.textContent='Heildartími þarf að ná yfir fyrsta tímabilið.';return;}
    if(d.macro&&!b.osc){error.textContent='Virkjaðu OSC fyrir borðið fyrst.';return;}
    if(d.macro||d.prune){
      const warning=[d.prune?'Eldri afritum verður eytt samkvæmt reglunni.':'',d.macro?'Makró '+d.macro+' verður ræst á ljósaborðinu á völdum tímum.':''].join(' ');
      if(!confirm(warning+' Vista?'))return;
      d.confirm=true;
    }
    button.disabled=true;
    try{await submit(d);}catch(e){error.textContent=e.message;}finally{button.disabled=false;}
  };
  box.replaceChildren(form);
}

export function overview(c){
  const r=c.report,gb=n=>(n/1073741824).toLocaleString('is',{maximumFractionDigits:2})+' GiB';
  const date=t=>new Date(t*1000).toISOString().slice(0,16).replace('T',' ');
  return [r.latest||'Engin skráð sýning', (r.count||0)+' útgáfur · '+gb(r.size||0),
    gb(c.disk.free)+' laus af '+gb(c.disk.total),
    c.checking?'Sannprófun í gangi':r.verified?(r.bad?'Villa við sannprófun':'Sannreynt')+' · '+date(r.verified)+' UTC':'Bíður sannprófunar',
    r.mirrored?'Aukaafrit · '+date(r.mirrored)+' UTC':''].filter(Boolean).join('  /  ');
}
