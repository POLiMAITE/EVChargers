"use strict";
const COL={};
function readCOL(){const c=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();COL.free=c("--good");COL.busy=c("--busy");COL.ooo=c("--bad");COL.nodata=c("--nodata")}
readCOL();
const POW=[[22,"#9ec5f4","pow.0"],[50,"#5aa0ec","pow.1"],[150,"#257de0","pow.2"],[1e9,"#0b4a99","pow.3"]];
let colorMode="state";
const STATE_KEYS=["free","busy","ooo","nodata"],SL=k=>tt("st."+k);
const NF={},fmt={format:n=>(NF[LANG]||(NF[LANG]=new Intl.NumberFormat(LOC[LANG],{useGrouping:"always"}))).format(n)};
let SUM,SER,PTS,activeCountry="ALL"/* o el id de la fuente: su posicion cambia entre publicaciones */,activeStates=new Set(["free","busy","ooo","nodata"]),map;
/* ---- estado compartible: la URL guarda idioma, pais, color, estados, grafica, patron semanal y vista del mapa (la pestana va en el #) ---- */
const urlParams=()=>{try{return new URLSearchParams(location.search)}catch(e){return new URLSearchParams()}};
function urlView(){const v=(urlParams().get("view")||"").split(",").map(Number);return v.length===3&&v.every(Number.isFinite)&&Math.abs(v[0])<=85&&Math.abs(v[1])<=180&&v[2]>=1&&v[2]<=19?v:null}
const URL_VIEW=urlView();  // se lee UNA vez al arrancar: syncUrl reescribe la URL antes de que exista el mapa
function applyUrlState(){const p=urlParams(),ids=SUM.sources.map(s=>s.id);
  const c=p.get("c");if(c&&ids.includes(c))activeCountry=c;
  if(p.get("color")==="power")colorMode="power";
  const st=(p.get("st")||"").split(",").filter(x=>STATE_KEYS.includes(x));if(st.length)activeStates=new Set(st);
  const ev=p.get("ev");if(EV_METRICS.some(m=>m[0]===ev))evMetric=ev;
  const evs=(p.get("evs")||"").split(",").filter(x=>ids.includes(x));if(evs.length)evSel=new Set(evs);
  const wk=p.get("wk");if(wk&&ids.includes(wk))weeklySel=wk}
function syncUrl(){const p=new URLSearchParams();p.set("lang",LANG);
  if(SUM){if(activeCountry!=="ALL")p.set("c",activeCountry);
    if(colorMode!=="state")p.set("color",colorMode);if(activeStates.size<4)p.set("st",[...activeStates].join(","));
    if(evMetric!=="use")p.set("ev",evMetric);
    if(evSel&&SER){const live=evLive();if(evSel.size!==live.length)p.set("evs",[...evSel].join(","))}
    if(weeklySel)p.set("wk",weeklySel);
    if(map&&map.getCenter){const c=map.getCenter(),z=map.getZoom();if(Math.abs(c.lat-49)>.01||Math.abs(c.lng-8)>.01||Math.abs(z-4)>.05)p.set("view",[c.lat.toFixed(3),c.lng.toFixed(3),z.toFixed(1)].join(","))}else if(URL_VIEW)p.set("view",URL_VIEW.join(","))}
  try{history.replaceState(null,"",location.pathname+"?"+p.toString()+location.hash)}catch(e){}}
window.syncUrl=syncUrl;
function shareLink(){const b=document.getElementById("share");if(!b)return;
  b.onclick=async()=>{syncUrl();const url=location.href;
    try{await navigator.clipboard.writeText(url)}catch(e){const t=document.createElement("textarea");t.value=url;t.style.position="fixed";document.body.append(t);t.select();try{document.execCommand("copy")}catch(_){}t.remove()}
    const l=b.querySelector(".lbl");l.textContent=tt("share.done");b.classList.add("ok");setTimeout(()=>{b.classList.remove("ok");l.textContent=tt("share.btn")},1800)}}

const el=(t,a={},...ch)=>{const e=document.createElement(t);for(const[k,v]of Object.entries(a))k==="text"?e.textContent=v:e.setAttribute(k,v);ch.forEach(c=>e.append(c));return e};
const SHAPE={"lbl.free":"","lbl.op":"","sm.use":"sq","lbl.chg":"sq","lbl.occ":"sq","lbl.ooo":"di","lbl.unk":"ring"};
const dotEl=(col,key)=>{const k=SHAPE[key]||"";return el("span",{class:"dot"+(k?" "+k:""),style:`background:${col}`})};
const ago=iso=>{if(!iso)return null;const m=Math.round((Date.now()-new Date(iso))/60000);return m<1?tt("ago.lt1"):m<60?tt("ago.min",m):m<1440?tt("ago.hm",Math.floor(m/60),m%60):tt("ago.d",Math.floor(m/1440))};
const health=(iso,cad=15)=>{if(!iso)return["✕",tt("h.nodata")];const m=(Date.now()-new Date(iso))/60000;return m<=cad*3?["✓",tt("h.ok")]:m<=Math.max(180,cad*4)?["!",tt("h.late")]:["✕",tt("h.stale")]};
const SN=s=>srcName(s.id,s.name);

/* summary.json dice que ficheros de series y de puntos son los SUYOS (nombre con el hash del contenido): nunca se mezclan dos publicaciones.
   Si la web se publica justo entre medias, el fichero antiguo ya no existe: se vuelve a leer summary.json y se reintenta. */
let FILES={};
const RETRY_MS=[1500,4000],getJSON=(f,q)=>fetch("data/"+f+(q||"")).then(r=>{if(!r.ok)throw new Error(f+" "+r.status);return r.json()});
async function fetchData(){
  for(let i=0;;i++)try{
    const q="?"+Math.floor(Date.now()/60000)+(i?"."+i:""),sum=await getJSON("summary.json",q),f=sum.files||{};
    const get=(k,cur)=>f[k]?(f[k]===FILES[k]&&cur?cur:getJSON(f[k])):getJSON(k+".json",q);  // mismo nombre = mismo contenido: no se vuelve a descargar
    const[ser,pts]=await Promise.all([get("series",SER),get("points",PTS)]);
    [SUM,SER,PTS,FILES]=[sum,ser,pts,f];return
  }catch(e){if(i>=RETRY_MS.length)throw e;await new Promise(r=>setTimeout(r,RETRY_MS[i]))}
}
function loadError(e){const g=document.getElementById("gen");g.textContent=tt("err.load");g.classList.add("err");console.error(e);
  const k=document.getElementById("kpis");k.textContent="";const b=el("button",{class:"chip",type:"button",text:tt("retry")});b.onclick=()=>location.reload();
  k.append(el("div",{class:"card"},el("p",{class:"err",text:tt("err.loadfull",e.message)}),b))}
async function load(){
  try{await fetchData();
    document.getElementById("kpis").textContent="";
    applyUrlState();
    header();hero();kpis();filters();initMap();charts();weekly();quality();sumTable();downloads();locate();search();shareLink();
  }catch(e){loadError(e)}
}
/* Redibuja sin perder el foco del teclado: los controles se vuelven a crear y se reconocen por su data-k. */
function keepFocus(draw){const a=document.activeElement,k=a&&a.dataset?a.dataset.k:null;draw();if(k&&!a.isConnected){const n=document.querySelector(`[data-k="${k}"]`);if(n)n.focus({preventScroll:true})}}
/* Actualiza cifras, gráficas y mapa SIN recargar la página (se conserva la vista del mapa y los filtros). */
async function softRefresh(){
  const all=evSel&&evLive().every(s=>evSel.has(s.id));
  try{await fetchData()}catch(e){console.error("actualización omitida:",e);return}
  try{
    if(activeCountry!=="ALL"&&!SUM.sources.some(s=>s.id===activeCountry))activeCountry="ALL";  // la fuente filtrada ya no se publica
    if(all)evSel=null;  // con todas las series marcadas, una fuente nueva entra marcada
    document.getElementById("gen").classList.remove("err");
    keepFocus(()=>{header();hero();kpis();filters();charts();weekly();quality();sumTable();refresh()});
  }catch(e){loadError(e)}
}
function hero(){const box=document.getElementById("hero");box.textContent="";
  const live=SUM.sources.filter(s=>s.live&&s.evse_total&&!s.operational_only),chS=live.filter(s=>s.has_charging);
  const sum=(a,f)=>a.reduce((t,s)=>t+f(s),0);
  const chg=sum(chS,s=>(s.counts.charging||0)),avail=sum(live,s=>(s.counts.available||0)),tot=sum(live,s=>s.evse_total);
  let mw=0;for(const p of PTS){if(p[10]&&SUM.sources[p[2]].has_charging)mw+=p[5]*p[9]}mw/=1000;
  const allLive=SUM.sources.filter(s=>s.live&&s.evse_total);const ok=allLive.filter(s=>s.stale_minutes!=null&&s.stale_minutes<=(s.cadence_min||15)*3).length;
  [[fmt.format(chg),tt("hero.chg.t"),tt("hero.chg.n",chS.map(s=>s.country).join(", "))],
   [fmt.format(avail),tt("hero.free.t"),tt("hero.free.n",fmt.format(tot),new Set(live.map(s=>s.country)).size)],
   [fmt.format(Math.round(mw))+" MW",tt("hero.mw.t"),tt("hero.mw.n")],
   [ok+"/"+allLive.length,tt("hero.fresh.t"),tt("hero.fresh.n")]].forEach(([n,t,note])=>{
    const c=el("div",{class:"stat",title:note});c.append(el("div",{class:"n",text:n}),el("div",{class:"t",text:t}),el("span",{class:"sr",text:note}));box.append(c)})}
function themeInit(){const r=document.documentElement,btn=document.getElementById("theme");
  const cur=()=>r.dataset.theme||(matchMedia("(prefers-color-scheme:dark)").matches?"dark":"light");
  const apply=t=>{r.dataset.theme=t;try{localStorage.setItem("theme",t)}catch(e){}readCOL();dimMap();if(SER){charts();document.getElementById("kpis").textContent="";kpis();quality();paint();legend()}};
  try{const t=localStorage.getItem("theme");if(t)r.dataset.theme=t}catch(e){}readCOL();
  btn.onclick=()=>apply(cur()==="dark"?"light":"dark")}
function dimMap(){if(!map||!map.getLayer("osm"))return;const d=(document.documentElement.dataset.theme||(matchMedia("(prefers-color-scheme:dark)").matches?"dark":"light"))==="dark";
  map.setPaintProperty("osm","raster-brightness-max",d?.38:1);map.setPaintProperty("osm","raster-saturation",d?-.5:0)}
themeInit();
function header(){const g=SUM.generated_utc;if(!g)return;const[i,t]=health(g);
  document.getElementById("gen").textContent=`${i} ${tt("gen",ago(g))}`;
  document.getElementById("genAbs").textContent=new Date(g).toLocaleString(LOC[LANG],{dateStyle:"medium",timeStyle:"short"})+" "+tt("local")}

const pct=v=>v.toLocaleString(LOC[LANG],{minimumFractionDigits:1,maximumFractionDigits:1});
let donutReset=null;
document.addEventListener("pointerdown",e=>{if(donutReset&&!(e.target.closest&&e.target.closest(".donut,.kpi .sl"))){donutReset();donutReset=null}});
function donut(c,rows,main,label,total){const R=50,C=2*Math.PI*R,ns="http://www.w3.org/2000/svg",S=(n,a)=>{const e=document.createElementNS(ns,n);for(const[k,v]of Object.entries(a))e.setAttribute(k,v);return e};
  const svg=S("svg",{viewBox:"0 0 120 120",class:"donut",role:"img","aria-label":rows.map(([n,v])=>tt(n)+" "+pct(v)+" %").join(", ")});
  const ring=S("circle",{cx:60,cy:60,r:R,fill:"none",stroke:"var(--grid)","stroke-width":14});ring.style.pointerEvents="none";svg.append(ring);
  const tot=rows.reduce((t,[,v])=>t+v,0)||1,segs=[];let off=0;
  const a=S("text",{x:60,y:61,class:"dn","aria-hidden":"true"}),b=S("text",{x:60,y:76,class:"dl","aria-hidden":"true"});
  const setC=(v,l)=>{a.textContent="";const n1=S("tspan",{});n1.textContent=pct(v);const n2=S("tspan",{class:"dp",dx:2});n2.textContent="%";a.append(n1,n2);b.textContent="";let parts=[l];if(l.length>13){const sp=[...l].map((ch,ix)=>ch===" "?ix:-1).filter(x=>x>0),mid=sp.reduce((m,x)=>Math.abs(x-l.length/2)<Math.abs(m-l.length/2)?x:m,sp[0]);if(sp.length)parts=[l.slice(0,mid),l.slice(mid+1)]}
    parts.forEach((t,ix)=>{const ts=S("tspan",{x:60,dy:ix?10:0});ts.textContent=t;b.append(ts)})};
  rows.forEach(([n,v,col],ix)=>{if(v<=0){segs[ix]=null;return}const len=C*v/tot,gap=len>4?1.6:0;
    const seg=S("circle",{cx:60,cy:60,r:R,fill:"none",stroke:col,"stroke-width":14,"stroke-dasharray":`${Math.max(len-gap,.5)} ${C}`,"stroke-dashoffset":-off,transform:"rotate(-90 60 60)"});seg.style.cursor="pointer";svg.append(seg);segs[ix]=seg;off+=len});
  svg.append(a,b);c.append(svg);setC(main,label);
  const g=el("div",{class:"slegend"}),lrows=[];
  const tr0=el("div",{class:"sl tot"});tr0.append(el("span",{text:tt("sm.total")}),el("b",{text:fmt.format(total)}),el("i",{text:""}));g.append(tr0);
  rows.forEach(([n,v,col,cnt],ix)=>{const r=el("div",{class:"sl"}),l=el("span");l.append(dotEl(col,n),tt(n));r.append(l,el("b",{text:fmt.format(cnt)}),el("i",{text:pct(v)+" %"}));g.append(r);lrows[ix]=r});
  const reset=()=>{segs.forEach(s=>{if(s){s.style.opacity=1;s.setAttribute("stroke-width",14)}});lrows.forEach(r=>r.classList.remove("on"));setC(main,label)};
  const focus=ix=>{if(donutReset&&donutReset!==reset)donutReset();segs.forEach((s,k)=>{if(s){s.style.opacity=k===ix?1:.3;s.setAttribute("stroke-width",k===ix?17:14)}});lrows.forEach((r,k)=>r.classList.toggle("on",k===ix));setC(rows[ix][1],tt(rows[ix][0]));donutReset=reset};
  const wire=(e,ix)=>{e.addEventListener("pointerenter",()=>focus(ix));e.addEventListener("pointerdown",()=>focus(ix));e.addEventListener("pointerleave",ev=>{if(ev.pointerType!=="touch"){reset();if(donutReset===reset)donutReset=null}})};
  segs.forEach((s,ix)=>{if(s)wire(s,ix)});lrows.forEach((r,ix)=>wire(r,ix));c.append(g)}
/* Reparto de una fuente: libres + en uso + fuera de servicio + (en servicio sin ocupacion) + desconocidos = total. Lo usan los quesitos y la tabla.
   En las fuentes que dan ocupacion, los puntos "en servicio" sin ocupacion conocida (op) cuentan como desconocidos: no se sabe si estan libres. */
function split(s){const c=s.counts||{},rep=!!s.operational_only,tot=s.evse_total||0,op=c.operational||0,ooo=c.out_of_order||0;
  const free=c.available||0,use=(c.charging||0)+(c.occupied||0)+(c.reserved||0);return{rep,tot,op,ooo,free,use,unk:Math.max(0,tot-ooo-(rep?op:free+use))}}
function kpis(){const box=document.getElementById("kpis"),cat=document.getElementById("kpisCat"),cats=[];box.textContent="";cat.textContent="";
  SUM.sources.forEach(s=>{const c=el("div",{class:"card kpi"});
    c.append(el("h3",{text:SN(s)}));
    if(s.live&&!s.evse_total){c.append(el("div",{class:"lbl",text:tt("kpi.prep")}));c.append(el("div",{class:"big",text:tt("kpi.nocap")}));c.append(el("div",{class:"lbl",text:tt("kpi.first")}))}
    else if(s.live){const[i,t]=health(s.last_capture_utc,s.cadence_min);
      c.append(el("div",{class:"lbl",text:tt("kpi.last",i,t,ago(s.last_capture_utc)||"—")}));
      const{rep,tot,op,ooo:oo,free:fr,use:us,unk:un}=split(s),p=n=>tot?100*n/tot:0;
      if(rep){
        donut(c,[["lbl.op",p(op),COL.free,op],["lbl.ooo",p(oo),COL.ooo,oo],["lbl.unk",p(un),COL.nodata,un]],p(op),tt("kpi.c.op"),tot);
        c.append(el("div",{class:"lbl note",text:tt("sm.tip.reve")}));box.append(c);return}
      donut(c,[["lbl.free",p(fr),COL.free,fr],["sm.use",p(us),COL.busy,us],["lbl.ooo",p(oo),COL.ooo,oo],["lbl.unk",p(un),COL.nodata,un]],p(us),tt("kpi.c.use"),tot);
      if(op)c.append(el("div",{class:"lbl note",text:tt("kpi.opnote",fmt.format(op))}));
      if((s.feeds_down||[]).length)c.append(el("div",{class:"lbl note",text:tt("kpi.feeds",s.feeds_down.map(f=>f.name).join(", "))}));
    }else{cats.push(tt("kpi.catline",SN(s),fmt.format(s.evse_total),fmt.format(s.stations),s.static_date||"—"));return}
    box.append(c)});
  cat.hidden=!cats.length;cat.textContent=cats.length?tt("kpi.catlabel")+" "+cats.join(" · "):""}

/* Tabla comparativa (pestana Datos): puntos totales, libres, en uso, fuera de servicio y desconocidos (numero y %), mini barra y orden por columna */
let tSort={c:0,d:1};
function sumTable(){const box=document.getElementById("table"),notes=[];box.textContent="";
  const COLS=[["t.src"],["sm.total"],["lbl.free",COL.free,"lbl.free"],["sm.use",COL.busy,"lbl.chg"],["lbl.ooo",COL.ooo,"lbl.ooo"],["lbl.unk",COL.nodata,"lbl.unk"],["sm.dist"]];
  const t=el("table",{class:"sumt"}),hr=el("tr");
  COLS.forEach(([k,col,shape],ix)=>{const th=el("th",{scope:"col","aria-sort":tSort.c===ix?(tSort.d>0?"ascending":"descending"):"none"});
    if(k==="sm.dist"){th.append(tt(k))}else{const bt=el("button",{type:"button",class:"sortbtn","data-k":"t-"+ix});if(col)bt.append(dotEl(col,shape));bt.append(tt(k)+(tSort.c===ix?(tSort.d>0?" ▲":" ▼"):""));bt.onclick=()=>{tSort={c:ix,d:tSort.c===ix?-tSort.d:(ix===0?1:-1)};keepFocus(sumTable)};th.append(bt)}
    if(k==="sm.use")th.title=tt("sm.use.tip");hr.append(th)});
  const thead=el("thead");thead.append(hr);t.append(thead);const tb=el("tbody");t.append(tb);
  const num=(td,n,tot,label,tip)=>{td.setAttribute("data-label",label);if(n==null){td.append(el("span",{class:"n",text:"—"}));if(tip)td.title=tip;return}td.append(el("span",{class:"n",text:fmt.format(n)}),el("span",{class:"p",text:pct(tot?100*n/tot:0)+" %"}))};
  const mini=(vals)=>{const w=el("span",{class:"mb","aria-hidden":"true"});vals.forEach(([n,col,k])=>{if(n>0)w.append(el("span",{style:`flex:${n} 1 0;background:${col}`,title:tt(k)+" "+fmt.format(n)}))});return w};
  const sum={tot:0,free:0,use:0,ooo:0,unk:0};
  const val=(s,ix)=>{const v=split(s);return ix===0?SN(s):ix===1?v.tot:ix===2?(v.rep?null:v.free):ix===3?(v.rep?null:v.use):ix===4?v.ooo:v.unk};
  const ordered=SUM.sources.filter(s=>s.live).sort((a,b)=>{if(tSort.c>=6)return 0;const x=val(a,tSort.c),y=val(b,tSort.c);if(x==null&&y==null)return 0;if(x==null)return 1;if(y==null)return -1;return(typeof x==="string"?x.localeCompare(y,LOC[LANG]):x-y)*tSort.d});
  ordered.forEach(s=>{
    const tr=el("tr"),th=el("th",{scope:"row"});th.append(el("span",{text:SN(s)}));
    if(!s.evse_total){th.append(el("span",{class:"st",text:tt("kpi.prep")}));tr.append(th);const td=el("td",{colspan:6,text:tt("kpi.nocap")});tr.append(td);tb.append(tr);return}
    const[i,h]=health(s.last_capture_utc,s.cadence_min);th.append(el("span",{class:"st",text:`${i} ${h} · ${ago(s.last_capture_utc)||"—"}`}));tr.append(th);
    const{rep,tot,op,free,use,ooo,unk}=split(s);
    const td0=el("td");num(td0,tot,0,tt("sm.total"));td0.querySelector(".p")?.remove();tr.append(td0);
    [[free,"lbl.free"],[use,"sm.use"],[ooo,"lbl.ooo"],[unk,"lbl.unk"]].forEach(([n,k],ix)=>{const td=el("td");const na=rep&&(ix===0||ix===1);num(td,na?null:n,tot,tt(k),tt("sm.tip.reve"));tr.append(td)});
    const dt=el("td",{class:"dist"});dt.append(mini(rep?[[op,COL.free,"lbl.op"],[ooo,COL.ooo,"lbl.ooo"],[unk,COL.nodata,"lbl.unk"]]:[[free,COL.free,"lbl.free"],[use,COL.busy,"sm.use"],[ooo,COL.ooo,"lbl.ooo"],[unk,COL.nodata,"lbl.unk"]]));tr.append(dt);tb.append(tr);
    if(rep)notes.push(tt("sm.repnote",SN(s),pct(s.pct_operational||0),fmt.format(tot)));
    else{sum.tot+=tot;sum.free+=free;sum.use+=use;sum.ooo+=ooo;sum.unk+=unk;if(op)notes.push(tt("sm.opnote",SN(s),fmt.format(op)))}});
  const tf=el("tr",{class:"tot"}),tth=el("th",{scope:"row"});tth.append(el("span",{text:tt("sm.totalrow")}));tf.append(tth);
  const t0=el("td");num(t0,sum.tot,0,tt("sm.total"));t0.querySelector(".p")?.remove();tf.append(t0);
  [[sum.free,"lbl.free"],[sum.use,"sm.use"],[sum.ooo,"lbl.ooo"],[sum.unk,"lbl.unk"]].forEach(([n,k])=>{const td=el("td");num(td,n,sum.tot,tt(k));tf.append(td)});
  const dtt=el("td",{class:"dist"});dtt.append(mini([[sum.free,COL.free,"lbl.free"],[sum.use,COL.busy,"sm.use"],[sum.ooo,COL.ooo,"lbl.ooo"],[sum.unk,COL.nodata,"lbl.unk"]]));tf.append(dtt);tb.append(tf);
  box.append(t);if(notes.length)box.append(el("p",{class:"sumnote",text:notes.join(" ")}))}

function stateOf(p){/* p=[lat,lon,src,tot,av,chg,occ,ooo,unk,kw,live]. Prioridad: libres > ocupados/cargando > fuera de servicio > sin datos */
  if(!p[10]||!p[3])return"nodata";if(SUM.sources[p[2]].operational_only)return p[7]===p[3]?"ooo":"nodata";const av=p[4],chg=p[5],occ=p[6],ooo=p[7];if(av>0)return"free";if(chg+occ>0)return"busy";if(ooo>0)return"ooo";return"nodata"}
function filters(){
  const fc=document.getElementById("fCountry"),fs=document.getElementById("fState"),fm=document.getElementById("fMode");[fc,fs,fm].forEach(x=>x.textContent="");
  const mk=(box,label,on,fn,k)=>{const b=el("button",{class:"chip","aria-pressed":on,type:"button","data-k":k,text:label});b.onclick=()=>{fn(b)};box.append(b);return b};
  const cbtns=[];
  const add=(code,label)=>{const b=mk(fc,label,code===activeCountry,()=>{activeCountry=code;cbtns.forEach(([c,x])=>x.setAttribute("aria-pressed",c===code));refresh();fsum()},"c-"+code);cbtns.push([code,b])};
  add("ALL",tt("f.all"));SUM.sources.forEach(s=>add(s.id,SN(s)));
  const mbtns=[];
  [["state",tt("f.mstate")],["power",tt("f.mpower")]].forEach(([k,l])=>{const b=mk(fm,l,k===colorMode,()=>{colorMode=k;mbtns.forEach(([c,x])=>x.setAttribute("aria-pressed",c===k));paint();legend();fsum()},"f-"+k);mbtns.push([k,b])});
  STATE_KEYS.forEach(k=>mk(fs,SL(k),activeStates.has(k),b=>{activeStates.has(k)?activeStates.delete(k):activeStates.add(k);b.setAttribute("aria-pressed",activeStates.has(k));refresh();fsum()},"e-"+k));
  legend();fsum();
}
const fsum=()=>{const n=(activeCountry!=="ALL"?1:0)+(colorMode!=="state"?1:0)+(activeStates.size<4?1:0),e=document.getElementById("fBadge");if(e){e.hidden=!n;e.textContent=n}syncUrl()};
function initFPanel(){const b=document.getElementById("fBtn"),p=document.getElementById("fPanel");if(!b||!p)return;
  const set=o=>{p.hidden=!o;b.setAttribute("aria-expanded",o)};b.onclick=()=>set(p.hidden);
  document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!p.hidden){set(false);b.focus()}})}
function legend(){const lg=document.getElementById("legend");lg.textContent="";
  const items=colorMode==="power"?POW.map(x=>[x[1],tt(x[2])]).concat([["#8a8a8a",tt("pow.unk")]]):STATE_KEYS.map(k=>[COL[k],SL(k),{free:"",busy:"sq",ooo:"di",nodata:"ring"}[k]]);
  items.forEach(([c,t,k])=>{const s=el("span");s.append(el("span",{class:"dot"+(k?" "+k:""),style:`background:${c}`}),t);lg.append(s)})}
function paint(){if(!map||!map.getLayer("pt"))return;
  map.setPaintProperty("pt","circle-color",colorMode==="power"?["step",["get","kw"],"#8a8a8a",.001,POW[0][1],22.001,POW[1][1],50.001,POW[2][1],150.001,POW[3][1]]
    :["match",["get","st"],"free",COL.free,"busy",COL.busy,"ooo",COL.ooo,COL.nodata]);
  /* sin datos = anillo hueco (relleno casi transparente + borde grueso); en modo potencia no aplica */
  map.setPaintProperty("pt","circle-opacity",colorMode==="power"?1:["match",["get","st"],"nodata",.12,1])}
function features(){const f=[],only=activeCountry==="ALL"?null:SUM.sources.findIndex(s=>s.id===activeCountry);for(const p of PTS){if(only!==null&&p[2]!==only)continue;const st=stateOf(p);if(!activeStates.has(st))continue;
  f.push({type:"Feature",geometry:{type:"Point",coordinates:[p[1],p[0]]},properties:{st,src:p[2],tot:p[3],av:p[4],chg:p[5],occ:p[6],ooo:p[7],unk:p[8],kw:p[9],lv:p[10]}})}return{type:"FeatureCollection",features:f}}
function initMap(){
  try{
    if(typeof maplibregl==="undefined")throw new Error("maplibre no disponible");
    const V=URL_VIEW;map=new maplibregl.Map({container:"map",center:V?[V[1],V[0]]:[8,49],zoom:V?V[2]:4,minZoom:1,style:{version:8,sources:{osm:{type:"raster",tiles:["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],tileSize:256,attribution:"© OpenStreetMap"}},layers:[{id:"osm",type:"raster",source:"osm"}]}});
  }catch(e){map=null;mapFail(e);return}
  map.addControl(new maplibregl.NavigationControl({showCompass:false}));
  let vT=null;map.on("moveend",()=>{clearTimeout(vT);vT=setTimeout(syncUrl,400)});
  map.on("error",e=>{const m=document.getElementById("mapmsg");if(m&&e&&e.error&&!m.dataset.shown){m.dataset.shown=1;m.textContent=tt("map.err")}});
  map.on("load",()=>{
    map.addSource("st",{type:"geojson",data:features(),cluster:true,clusterRadius:42,clusterMaxZoom:11});
    /* grupos: icono con el numero dibujado en un canvas (sin servidor de tipografias externo) */
    map.on("styleimagemissing",e=>{if(!e.id.startsWith("cl-"))return;const lab=e.id.slice(3),n=lab.endsWith("k")?parseFloat(lab)*1000:parseFloat(lab),r=n>=5000?30:n>=500?24:n>=50?18:14,px=2,sz=(r+3)*2*px,cv=document.createElement("canvas");cv.width=cv.height=sz;
      const g=cv.getContext("2d");g.scale(px,px);const c=r+3;g.beginPath();g.arc(c,c,r,0,6.2832);g.fillStyle="rgba(52,68,90,.92)";g.fill();g.lineWidth=2;g.strokeStyle="#fff";g.stroke();
      g.fillStyle="#fff";g.font="600 "+(r>=24?13:12)+"px Figtree, system-ui, sans-serif";g.textAlign="center";g.textBaseline="middle";g.fillText(lab,c,c+.5);
      map.addImage(e.id,{width:sz,height:sz,data:g.getImageData(0,0,sz,sz).data},{pixelRatio:px})});
    map.addLayer({id:"cl",type:"symbol",source:"st",filter:["has","point_count"],layout:{"icon-image":["concat","cl-",["get","point_count_abbreviated"]],"icon-allow-overlap":true,"icon-ignore-placement":true}});
    map.addLayer({id:"pt",type:"circle",source:"st",filter:["!",["has","point_count"]],paint:{"circle-radius":["interpolate",["linear"],["zoom"],5,4,12,8],"circle-stroke-width":["match",["get","st"],"ooo",3.5,"nodata",3,2],"circle-stroke-color":["match",["get","st"],"ooo","#111111","nodata",COL.nodata,"#ffffff"],
      /* ademas del color: fuera de servicio = borde grueso oscuro, sin datos = anillo */
      "circle-color":["match",["get","st"],"free",COL.free,"busy",COL.busy,"ooo",COL.ooo,COL.nodata]}});
    paint();dimMap();
    map.on("click","cl",e=>{const id=e.features[0].properties.cluster_id;map.getSource("st").getClusterExpansionZoom(id).then(z=>map.easeTo({center:e.features[0].geometry.coordinates,zoom:z+.5}))});
    map.on("click","pt",e=>{const p=e.features[0].properties,s=SUM.sources[p.src];
      const box=el("div");box.append(el("b",{text:SN(s)}));
      const line=(n,v)=>box.append(el("div",{text:`${n}: ${v}`}));
      line(tt("pp.points"),p.tot);
      if(s.live&&s.operational_only){line(tt("lbl.op"),p.unk);line(tt("lbl.ooo"),p.ooo);line(tt("pp.state"),tt("pp.stateop"));line(tt("pp.last"),ago(s.last_capture_utc)||"—")}
      else if(s.live&&p.lv){line(tt("lbl.free"),p.av);line(s.has_charging?tt("lbl.chg"):tt("lbl.occ"),s.has_charging?p.chg:(+p.occ+ +p.chg));if(s.has_charging&&p.occ>0)line(tt("pp.blocked"),p.occ);line(tt("lbl.ooo"),p.ooo);if(p.unk>0)line(tt("lbl.unk"),p.unk);line(tt("pp.last"),ago(s.last_capture_utc)||"—")}
      else line(tt("pp.state"),tt("pp.nolive"));
      if(p.kw>0)line(tt("pp.power"),`${p.kw} kW (${tt(p.kw<=22?"pw.slow":p.kw<=50?"pw.semi":p.kw<=150?"pw.fast":"pw.ultra")})`);
      new maplibregl.Popup({closeButton:true}).setLngLat(e.features[0].geometry.coordinates).setDOMContent(box).addTo(map)});
    const hp=new maplibregl.Popup({closeButton:false,closeOnClick:false,offset:12});
    map.on("mouseenter","cl",e=>{const n=e.features[0].properties.point_count;hp.setLngLat(e.features[0].geometry.coordinates).setText(tt("cl.hover",fmt.format(n))).addTo(map)});map.on("mouseleave","cl",()=>hp.remove());
    ["cl","pt"].forEach(l=>{map.on("mouseenter",l,()=>map.getCanvas().style.cursor="pointer");map.on("mouseleave",l,()=>map.getCanvas().style.cursor="")});
  })}
let mapDead=false;
function mapFail(e){mapDead=true;console.warn("mapa desactivado:",e&&e.message);const m=document.getElementById("mapmsg");if(m){m.dataset.shown=1;m.textContent=tt("map.nogl")}const mp=document.getElementById("map");if(mp)mp.hidden=true;document.querySelectorAll("#locate,#q").forEach(x=>x.disabled=true)}
function refresh(){const s=map&&map.getSource("st");if(s)s.setData(features())}

/* Muestra de una serie (leyenda, botones y recuadro): el MISMO trazo que su linea, para distinguirla tambien sin color. */
const SVGNS="http://www.w3.org/2000/svg";
const lineAttrs=(color,dash)=>({stroke:color,"stroke-width":2,"stroke-dasharray":dash||"none","stroke-linecap":dash?"butt":"round"});  // extremos rectos: los redondos tapan los huecos cortos
function keyEl(color,dash){const s=document.createElementNS(SVGNS,"svg"),l=document.createElementNS(SVGNS,"line");
  for(const[k,v]of Object.entries({class:"key",viewBox:"0 0 28 6",width:28,height:6,"aria-hidden":"true"}))s.setAttribute(k,v);
  for(const[k,v]of Object.entries({x1:1,x2:27,y1:3,y2:3,...lineAttrs(color,dash)}))l.setAttribute(k,v);s.append(l);return s}
/* ---- gráficas SVG (una escala, leyenda siempre con >=2 series, tooltip con cruceta) ---- */
function lineChart(boxId,tipId,series,field,colors){
  const box=document.getElementById(boxId),tip=document.getElementById(tipId);const hadFocus=box.contains(document.activeElement);box.textContent="";tip.setAttribute("aria-live","polite");tip.setAttribute("role","status");
  const val=typeof field==="function"?field:d=>d[field];
  const data=series.map(s=>({name:s.name,color:s.color,dash:s.dash,max:1.5*(s.cad||15)*6e4,pts:(SER[s.id]||[]).map(d=>({t:new Date(d.t).getTime(),v:val(d)}))})).filter(s=>s.pts.length>1);
  if(!data.length){box.append(el("p",{class:"sub",text:tt("ch.few")}));return}
  const cw=box.clientWidth,W=cw>0?Math.max(320,Math.min(1100,Math.round(cw))):520,H=W>700?340:W>480?270:230,m={l:40,r:12,t:10,b:24};const all=data.flatMap(s=>s.pts);
  const x0=Math.min(...all.map(p=>p.t)),x1=Math.max(...all.map(p=>p.t)),ymax=Math.max(1,Math.ceil(Math.max(...all.map(p=>p.v))*1.15));
  const X=t=>m.l+(W-m.l-m.r)*(t-x0)/((x1-x0)||1),Y=v=>H-m.b-(H-m.t-m.b)*v/ymax;
  const S=(n,a={},t)=>{const e=document.createElementNS(SVGNS,n);for(const[k,v]of Object.entries(a))e.setAttribute(k,v);if(t!==undefined)e.textContent=t;return e};
  const svg=S("svg",{viewBox:`0 0 ${W} ${H}`,width:"100%",role:"img","aria-label":tt("ch.aria")});
  for(let i=0;i<=4;i++){const v=ymax*i/4;svg.append(S("line",{x1:m.l,x2:W-m.r,y1:Y(v),y2:Y(v),stroke:"var(--grid)","stroke-width":1}),S("text",{x:m.l-6,y:Y(v)+4,"text-anchor":"end"},(ymax<5?pct(v):v.toFixed(0))+" %"))}
  svg.append(S("line",{x1:m.l,x2:W-m.r,y1:H-m.b,y2:H-m.b,stroke:"var(--axis)"}));
  for(let i=0;i<=4;i++){const t=x0+(x1-x0)*i/4;svg.append(S("text",{x:X(t),y:H-6,"text-anchor":i===4?"end":"middle"},new Date(t).toLocaleTimeString(LOC[LANG],{hour:"2-digit",minute:"2-digit"})))}
  data.forEach(s=>{svg.append(S("polyline",{points:s.pts.map(p=>`${X(p.t)},${Y(p.v)}`).join(" "),fill:"none","stroke-linejoin":"round",...lineAttrs(s.color,s.dash)}));
    const l=s.pts[s.pts.length-1];if(data.length<=4)svg.append(S("text",{x:W-m.r-2,y:Y(l.v)-6,"text-anchor":"end"},s.name))});
  const cross=S("line",{y1:m.t,y2:H-m.b,stroke:"var(--axis)","stroke-width":1,visibility:"hidden"});svg.append(cross);
  const hit=S("rect",{x:m.l,y:m.t,width:W-m.l-m.r,height:H-m.t-m.b,fill:"transparent",tabindex:0,role:"group","aria-label":tt("ch.hit")});svg.append(hit);
  /* Instantes de la cruceta: los de la serie con mas capturas, y los de las demas solo donde esa no llega. */
  const ref=data.reduce((a,s)=>s.pts.length>a.pts.length?s:a).pts.map(p=>p.t),r0=ref[0],r1=ref[ref.length-1],MIN=6e4;
  const times=ref.slice();all.map(p=>p.t).filter(t=>t<r0||t>r1).sort((a,b)=>a-b).forEach(t=>{if(times.every(x=>Math.abs(x-t)>=10*MIN))times.push(t)});times.sort((a,b)=>a-b);
  /* Valor de cada serie: su ultima captura en ese instante (con 10 min de margen, porque las fuentes no se capturan a la vez). Nunca una posterior,
     ni una de hace mas de 1,5 veces su cadencia; si es de otra hora (>15 min) se dice cual. */
  const at=(s,t)=>{let p=null;for(const q of s.pts){if(q.t>t+10*MIN)break;if(!p||Math.abs(q.t-t)<=Math.abs(p.t-t))p=q}return p&&t-p.t<=s.max?p:null},hhmm=t=>new Date(t).toLocaleTimeString(LOC[LANG],{hour:"2-digit",minute:"2-digit"});
  const show=cx=>{const r=svg.getBoundingClientRect(),c=x0+(x1-x0)*((cx-r.left)/r.width*W-m.l)/(W-m.l-m.r),t=times.reduce((a,b)=>Math.abs(b-c)<Math.abs(a-c)?b:a);
    cross.setAttribute("x1",X(t));cross.setAttribute("x2",X(t));cross.setAttribute("visibility","visible");
    tip.textContent="";tip.append(el("div",{class:"k",text:new Date(t).toLocaleString(LOC[LANG],{dateStyle:"short",timeStyle:"short"})}));
    data.forEach(s=>{const p=at(s,t),row=el("div");row.append(keyEl(s.color,s.dash),el("span",{class:"v",text:p?pct(p.v)+" %":"—"}),el("span",{class:"k",text:" "+s.name+(p&&Math.abs(p.t-t)>15*MIN?" · "+hhmm(p.t):"")}));tip.append(row)});
    const cr=box.parentElement.getBoundingClientRect(),x=cx-cr.left;tip.style.display="block";const w=tip.offsetWidth;tip.style.left=Math.max(0,x+12+w>cr.width?x-12-w:x+12)+"px";tip.style.top=(W>480?r.top:r.bottom)-cr.top+"px"};  // junto al cursor; en pantallas estrechas, debajo de la grafica para no taparla
  const hide=()=>{tip.style.display="none";cross.setAttribute("visibility","hidden")};
  let ki=times.length-1;const atIdx=i=>{ki=Math.max(0,Math.min(times.length-1,i));const r=svg.getBoundingClientRect();show(r.left+X(times[ki])/W*r.width)};
  hit.addEventListener("pointermove",e=>show(e.clientX));hit.addEventListener("pointerleave",hide);
  hit.addEventListener("focus",()=>atIdx(ki));hit.addEventListener("blur",hide);
  hit.addEventListener("keydown",e=>{const k=e.key;if(k==="ArrowLeft")atIdx(ki-1);else if(k==="ArrowRight")atIdx(ki+1);else if(k==="Home")atIdx(0);else if(k==="End")atIdx(times.length-1);else return;e.preventDefault()});
  box.append(svg);if(hadFocus)hit.focus();
  if(data.length>=2){const lg=el("div",{class:"legend"});data.forEach(s=>{const sp=el("span");sp.append(keyEl(s.color,s.dash),s.name);lg.append(sp)});box.append(lg)}
}
const EV_METRICS=[["use",d=>d.charging+d.occupied],["free",d=>d.available],["ooo",d=>d.out_of_order]],EV_DASH=["","7 3","2 3","8 3 2 3","","7 3","2 3","12 4","4 2","12 3 2 3","2 2 8 2","16 4","1 2"]; // 13 estilos color+trazo (antes 7: la 8.a fuente repetia el de la 1.a)
let evMetric="use",evSel=null;
const evOk=(s,m)=>s.live&&s.evse_total&&SER[s.id]&&(m==="ooo"||!s.operational_only);
const evLive=()=>SUM.sources.filter(s=>s.live&&s.evse_total&&SER[s.id]);
function charts(){const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const live=evLive();if(evSel===null)evSel=new Set(live.map(s=>s.id));
  const mb=document.getElementById("evMetric"),sb=document.getElementById("evSeries");mb.textContent="";sb.textContent="";
  EV_METRICS.forEach(([m])=>{const b=el("button",{class:"chip",type:"button","aria-pressed":m===evMetric,"data-k":"m-"+m,text:tt("m."+m)});b.onclick=()=>{evMetric=m;keepFocus(charts)};mb.append(b)});
  const all=SUM.sources.filter(s=>s.live),idx=id=>all.findIndex(s=>s.id===id),col=id=>css("--c"+(idx(id)%13+1)),dash=id=>EV_DASH[idx(id)%13];
  live.forEach(s=>{const ok=evOk(s,evMetric),on=ok&&evSel.has(s.id),a={class:"chip",type:"button","aria-pressed":on,"data-k":"s-"+s.id};
    if(!ok){a["aria-disabled"]="true";a.title=tt("ev.na")}
    const b=el("button",a);b.append(keyEl(col(s.id),dash(s.id)),SN(s));
    b.onclick=()=>{if(!ok)return;evSel.has(s.id)?evSel.delete(s.id):evSel.add(s.id);keepFocus(charts)};sb.append(b)});
  const fn=EV_METRICS.find(x=>x[0]===evMetric)[1],series=live.filter(s=>evOk(s,evMetric)&&evSel.has(s.id)).map(s=>({id:s.id,name:SN(s),color:col(s.id),dash:dash(s.id),cad:s.cadence_min}));
  lineChart("c1","t1",series,fn);document.getElementById("evNote").textContent=tt("ev.note."+evMetric);syncUrl()}
const dowNames=()=>tt("dow").split(",");
let weeklySel=null;
function weekly(){const W=SUM.weekly||{},ids=Object.keys(W),chips=document.getElementById("wSrc"),grid=document.getElementById("wGrid"),note=document.getElementById("wNote");
  chips.textContent="";grid.textContent="";note.textContent="";
  if(!ids.length){grid.append(el("p",{class:"sub",text:tt("w.none")}));return}
  const draw=id=>{const w=W[id],src=SUM.sources.find(x=>x.id===id);grid.textContent="";const DOW=dowNames(),sn=src?SN(src):id;document.getElementById("wDesc").textContent=tt("w.desc",tt("w.m."+w.metric)===("w.m."+w.metric)?tt("w.m.def"):tt("w.m."+w.metric),sn);
    const vals=w.grid.flat().filter(v=>v!=null),max=Math.max(1,...vals);
    const t=el("table",{"aria-label":tt("w.aria",sn)});t.append(el("caption",{text:tt("w.cap",sn),style:"position:absolute;left:-9999px"}));t.style.cssText="border-collapse:separate;border-spacing:2px;font-size:11px;min-width:640px";
    const h=el("tr");h.append(el("th",{scope:"col",text:tt("w.hdrday")}));for(let i=0;i<24;i++)h.append(el("th",{scope:"col",text:String(i).padStart(2,"0"),style:"text-align:center;font-weight:400;padding:0 2px;color:var(--ink2)"}));t.append(h);
    w.grid.forEach((row,d)=>{const tr=el("tr");tr.append(el("th",{scope:"row",text:DOW[d],style:"text-align:left;padding-right:6px;color:var(--ink2);font-weight:400"}));
      row.forEach((v,hh)=>{const hs=String(hh).padStart(2,"0"),lbl=v==null?tt("w.cellnone",DOW[d],hs):tt("w.cell",DOW[d],hs,pct(v));const td=el("td",{title:lbl,"aria-label":lbl});
        td.style.cssText=`height:22px;min-width:22px;border-radius:3px;background:${v==null?"var(--grid)":`color-mix(in srgb,var(--s1) ${Math.round(12+88*v/max)}%,var(--surface))`}`;tr.append(td)});t.append(tr)});
    grid.append(t);
    if(!vals.length){note.textContent=tt("w.nocells");return}const lo=Math.min(...vals),hi=Math.max(...vals);
    note.textContent=tt("w.note",w.days,tt(w.days===1?"w.day":"w.days"),pct(lo),pct(hi))+(w.days<7?tt("w.lt7"):"");};
  const first=ids.includes(weeklySel)?weeklySel:ids[0];
  const btns=[];ids.forEach(id=>{const src=SUM.sources.find(x=>x.id===id);const b=el("button",{class:"chip",type:"button","aria-pressed":id===first,"data-k":"w-"+id,text:src?SN(src):id});
    b.onclick=()=>{weeklySel=id;btns.forEach(x=>x.setAttribute("aria-pressed",x===b));draw(id);syncUrl()};btns.push(b);chips.append(b)});draw(first)}
function quality(){const Q=SUM.quality||{},box=document.getElementById("qTable");box.textContent="";
  const t=el("table",{class:"qt"}),h=el("tr");["q.h.src","q.h.days","q.h.avg"].forEach(x=>h.append(el("th",{scope:"col",text:tt(x)})));t.append(h);
  const lvl=p=>p>=90?["ok","✓"]:p>=60?["mid","!"]:["bad","✕"];let any=false;
  Object.entries(Q).forEach(([id,rows])=>{if(!rows.length)return;any=true;const src=SUM.sources.find(x=>x.id===id),tr=el("tr");
    tr.append(el("th",{scope:"row",text:src?SN(src):id}));const c=el("td"),box7=el("span",{class:"qdays"});let ok=0,ex=0;
    rows.forEach(r=>{const pct=Math.min(100,100*r.ok/r.expected),[k,ic]=lvl(pct);ok+=Math.min(r.ok,r.expected);ex+=r.expected;  // un dia con capturas de mas no tapa los huecos de otro
      box7.append(el("span",{class:"qd q-"+k,role:"img",title:tt("q.cell",r.date,r.ok,r.expected,pct.toFixed(0)),"aria-label":tt("q.cell",r.date,r.ok,r.expected,pct.toFixed(0)),text:ic}))});
    c.append(box7);const avg=100*ok/ex,[k2,ic2]=lvl(avg),a=el("td");a.append(el("span",{class:"qavg q-"+k2,text:`${ic2} ${avg.toFixed(0)} %`}));tr.append(c,a);t.append(tr)});
  if(!any){box.append(el("p",{class:"sub",text:tt("q.none")}));return}box.append(t)}
/* ---- descargas CSV (solo agregados, generados en el navegador) ---- */
function download(name,rows){const q=v=>{v=v==null?"":String(v);return /[",;\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v};
  const blob=new Blob(["\ufeff"+rows.map(r=>r.map(q).join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"});
  const a=el("a",{href:URL.createObjectURL(blob),download:name});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),4000)}
function downloads(){
  document.getElementById("dlSum").onclick=()=>download("resumen_fuentes.csv",[["fuente","pais","puntos","libres_pct","cargando_pct","ocupados_pct","fuera_servicio_pct","desconocido_pct","operativos_pct","ultima_captura_utc","generado_utc"]].concat(SUM.sources.map(s=>[s.id,s.country,s.evse_total,s.pct_available,s.has_charging?s.pct_charging:"",s.pct_occupied,s.pct_out_of_order,s.pct_unknown,(s.counts||{}).operational?s.pct_operational:"",s.last_capture_utc,SUM.generated_utc])));
  document.getElementById("dlSer").onclick=()=>download("series_24h.csv",[["fuente","t_utc","libres_pct","cargando_pct","ocupados_pct","fuera_servicio_pct"]].concat(Object.entries(SER).flatMap(([id,r])=>r.map(d=>[id,d.t,d.available,d.charging,d.occupied,d.out_of_order]))))}
/* ---- buscador de ciudades: lista propia (sin servicio de geocodificacion externo, nada sale de tu navegador) ---- */
const CITIES=("Viena,48.21,16.37;Graz,47.07,15.44;Linz,48.31,14.29;Salzburgo,47.81,13.04;Innsbruck,47.27,11.39;Luxemburgo,49.61,6.13;Esch-sur-Alzette,49.50,5.98;Ámsterdam,52.37,4.90;Róterdam,51.92,4.48;La Haya,52.08,4.31;Utrecht,52.09,5.12;Eindhoven,51.44,5.47;Groninga,53.22,6.57;Maastricht,50.85,5.69;Dublín,53.35,-6.26;Cork,51.90,-8.47;Galway,53.27,-9.05;Limerick,52.66,-8.63;Helsinki,60.17,24.94;Espoo,60.21,24.66;Tampere,61.50,23.76;Turku,60.45,22.27;Oulu,65.01,25.47;Rovaniemi,66.50,25.73;Jyväskylä,62.24,25.75;Vilna,54.69,25.28;Kaunas,54.90,23.89;Klaipėda,55.71,21.14;Šiauliai,55.93,23.31;Berlín,52.52,13.40;Hamburgo,53.55,9.99;Múnich,48.14,11.58;Colonia,50.94,6.96;Fráncfort,50.11,8.68;Stuttgart,48.78,9.18;Düsseldorf,51.23,6.78;Leipzig,51.34,12.37;Dresde,51.05,13.74;Hannover,52.37,9.74;Núremberg,49.45,11.08;Bremen,53.08,8.80;Friburgo,47.99,7.85;Karlsruhe,49.01,8.40;Zúrich,47.38,8.54;Ginebra,46.20,6.14;Basilea,47.56,7.59;Berna,46.95,7.45;Lausana,46.52,6.63;Lucerna,47.05,8.31;San Galo,47.42,9.38;Lugano,46.01,8.96;Madrid,40.42,-3.70;Barcelona,41.39,2.17;Valencia,39.47,-0.38;Sevilla,37.39,-5.98;Zaragoza,41.65,-0.89;Málaga,36.72,-4.42;Bilbao,43.26,-2.93;Palma,39.57,2.65;Las Palmas,28.12,-15.43;Santa Cruz de Tenerife,28.47,-16.25;Valladolid,41.65,-4.72;Vigo,42.24,-8.72;A Coruña,43.36,-8.41;Granada,37.18,-3.60;Murcia,37.99,-1.13;Alicante,38.35,-0.48;Pamplona,42.82,-1.64;Santander,43.46,-3.81;Oviedo,43.36,-5.85;Córdoba,37.89,-4.78;Toledo,39.86,-4.02;Salamanca,40.97,-5.66;San Sebastián,43.32,-1.98;Gijón,43.53,-5.66;París,48.86,2.35;Marsella,43.30,5.37;Lyon,45.76,4.84;Toulouse,43.60,1.44;Niza,43.70,7.27;Nantes,47.22,-1.55;Estrasburgo,48.57,7.75;Montpellier,43.61,3.88;Burdeos,44.84,-0.58;Lille,50.63,3.06;Rennes,48.11,-1.68;Reims,49.26,4.03;Ajaccio,41.92,8.74;Dijon,47.32,5.04;Grenoble,45.19,5.72;Londres,51.51,-0.13;Mánchester,53.48,-2.24;Birmingham,52.49,-1.90;Edimburgo,55.95,-3.19;Glasgow,55.86,-4.25;Bristol,51.45,-2.59;Leeds,53.80,-1.55;Belfast,54.60,-5.93;Oslo,59.91,10.75;Bergen,60.39,5.32;Trondheim,63.43,10.40;Stavanger,58.97,5.73;Tromsø,69.65,18.96;Estocolmo,59.33,18.07;Gotemburgo,57.71,11.97;Malmö,55.61,13.00;Upsala,59.86,17.64").split(";").map(x=>{const[n,a,o]=x.split(",");return{n,lat:+a,lon:+o}});
const CITY_EN={"Viena":"Vienna","Salzburgo":"Salzburg","Luxemburgo":"Luxembourg","Ámsterdam":"Amsterdam","Róterdam":"Rotterdam","La Haya":"The Hague","Groninga":"Groningen","Dublín":"Dublin","Vilna":"Vilnius","Berlín":"Berlin","Hamburgo":"Hamburg","Múnich":"Munich","Colonia":"Cologne","Fráncfort":"Frankfurt","Dresde":"Dresden","Núremberg":"Nuremberg","Friburgo":"Freiburg","Zúrich":"Zurich","Ginebra":"Geneva","Basilea":"Basel","Berna":"Bern","Lausana":"Lausanne","Lucerna":"Lucerne","San Galo":"St. Gallen","Sevilla":"Seville","París":"Paris","Marsella":"Marseille","Niza":"Nice","Estrasburgo":"Strasbourg","Burdeos":"Bordeaux","Londres":"London","Mánchester":"Manchester","Edimburgo":"Edinburgh","Estocolmo":"Stockholm","Gotemburgo":"Gothenburg","Upsala":"Uppsala"};
const CITY_FR={"Viena":"Vienne","Salzburgo":"Salzbourg","Luxemburgo":"Luxembourg","Ámsterdam":"Amsterdam","Róterdam":"Rotterdam","La Haya":"La Haye","Groninga":"Groningue","Dublín":"Dublin","Vilna":"Vilnius","Berlín":"Berlin","Hamburgo":"Hambourg","Múnich":"Munich","Colonia":"Cologne","Fráncfort":"Francfort","Núremberg":"Nuremberg","Friburgo":"Fribourg-en-Brisgau","Zúrich":"Zurich","Ginebra":"Genève","Basilea":"Bâle","Berna":"Berne","Lausana":"Lausanne","Lucerna":"Lucerne","San Galo":"Saint-Gall","Sevilla":"Séville","París":"Paris","Marsella":"Marseille","Niza":"Nice","Estrasburgo":"Strasbourg","Burdeos":"Bordeaux","Pamplona":"Pampelune","Londres":"Londres","Mánchester":"Manchester","Edimburgo":"Édimbourg","Estocolmo":"Stockholm","Gotemburgo":"Göteborg","Upsala":"Uppsala"};
const cityLabel=c=>LANG==="en"?(CITY_EN[c.n]||c.n):LANG==="fr"?(CITY_FR[c.n]||CITY_EN[c.n]||c.n):c.n,cityNames=c=>[c.n,CITY_EN[c.n]||c.n,CITY_FR[c.n]||c.n].map(x=>norm(x));
const norm=t=>t.normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase().trim();
let fillCities=()=>{};
function search(){const q=document.getElementById("q"),dl=document.getElementById("cities"),m=document.getElementById("mapmsg");
  fillCities=()=>{dl.textContent="";CITIES.slice().sort((a,b)=>cityLabel(a).localeCompare(cityLabel(b),LOC[LANG])).forEach(c=>dl.append(el("option",{value:cityLabel(c)})))};fillCities();
  const go=()=>{const v=norm(q.value);if(!v)return;const c=CITIES.find(x=>cityNames(x).includes(v))||CITIES.find(x=>cityNames(x).some(n=>n.startsWith(v)))||CITIES.find(x=>cityNames(x).some(n=>n.includes(v)));
    if(!c){m.textContent=tt("q.nf",q.value,CITIES.length);return}
    m.textContent="";q.value=cityLabel(c);if(map)map.flyTo({center:[c.lon,c.lat],zoom:10.5})};
  q.addEventListener("change",go);q.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();go()}})}
/* ---- ubicación del usuario: solo centra el mapa en su navegador ---- */
function locate(){const b=document.getElementById("locate"),m=document.getElementById("mapmsg");
  b.onclick=()=>{if(!navigator.geolocation){m.textContent=tt("geo.none");return}
    b.disabled=true;navigator.geolocation.getCurrentPosition(pos=>{b.disabled=false;m.textContent="";if(map)map.flyTo({center:[pos.coords.longitude,pos.coords.latitude],zoom:11})},()=>{b.disabled=false;m.textContent=tt("geo.fail")},{timeout:10000,maximumAge:600000})}}
document.addEventListener("click",e=>{if(e.target.closest&&e.target.closest("#toTable"))setTimeout(()=>document.getElementById("tableCard")?.focus(),0)});
const TABS=["resumen","mapa","evolucion","calidad","datos"],TAB_ALIAS={patron:"evolucion",tablecard:"datos"};
function showTab(id,focus,initial){if(!TABS.includes(id))id="resumen";
  TABS.forEach(t=>{const on=t===id,pn=document.getElementById(t),b=document.getElementById("tab-"+t);pn.hidden=!on;b.setAttribute("aria-selected",on);b.tabIndex=on?0:-1});
  if(id==="mapa"&&map)setTimeout(()=>map.resize(),0);
  if(id==="evolucion"&&SUM)charts();
  if(!(initial&&!location.hash)&&location.hash!=="#"+id)history.replaceState(null,"",location.pathname+location.search+"#"+id); // sin hash al entrar no se anade: el navegador saltaba a la seccion y tapaba el titulo
  if(focus)document.getElementById("tab-"+id).focus()}
function initTabs(){const fromHash=()=>{const h=location.hash.slice(1).toLowerCase();return TABS.includes(h)?h:(TAB_ALIAS[h]||"resumen")};
  TABS.forEach((t,i)=>{const b=document.getElementById("tab-"+t);b.onclick=()=>showTab(t);
    b.onkeydown=e=>{const k=e.key;let n=null;if(k==="ArrowRight")n=(i+1)%TABS.length;else if(k==="ArrowLeft")n=(i-1+TABS.length)%TABS.length;else if(k==="Home")n=0;else if(k==="End")n=TABS.length-1;if(n!==null){e.preventDefault();showTab(TABS[n],true)}}});
  window.addEventListener("hashchange",()=>showTab(fromHash()));showTab(fromHash(),false,true);
  if(TABS.includes(location.hash.slice(1)))window.addEventListener("load",()=>setTimeout(()=>scrollTo(0,0),0),{once:true})} // enlace compartido a una pestana: empezar arriba
initTabs();
let rzT=null;window.addEventListener("resize",()=>{clearTimeout(rzT);rzT=setTimeout(()=>{if(SUM&&!document.getElementById("evolucion").hidden)charts()},200)});
initFPanel();
window.onLang=()=>{if(!SUM)return;document.getElementById("mapmsg").textContent=mapDead?tt("map.nogl"):"";header();hero();kpis();filters();charts();weekly();quality();sumTable();fillCities()};
load();setInterval(()=>{if(SUM)header()},60000);setInterval(()=>{if(!document.hidden&&SUM)softRefresh()},600000);document.addEventListener("visibilitychange",()=>{if(!document.hidden&&SUM&&Date.now()-new Date(SUM.generated_utc)>900000)softRefresh()});
