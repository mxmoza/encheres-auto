/* Favori « + Suivi encan » : lu sur la page d'un lot (dans le navigateur de la personne),
   il ouvre le site avec le formulaire « Mes véhicules » déjà rempli. Rien n'est envoyé ailleurs.
   Source lisible ; index.html contient la même chose, encodée dans le lien du favori. */
(()=>{const d=document,T=(d.body.innerText||"").slice(0,80000),q=s=>{const e=d.querySelector(s);return e?(e.content||e.textContent||"").trim():""};
let ti=q('meta[property="og:title"]')||q("h1")||d.title;ti=ti.replace(/\s+[|–-]\s+[^|–-]*$/,"").trim();
const o={u:location.href,h:location.hostname,t:ti.slice(0,200)},n=s=>s.replace(/[\s ]/g,"").replace(/[.,]\d{2}$/,"").replace(/\D/g,"");
const v=T.match(/\b(?=[A-HJ-NPR-Z0-9]*\d)(?=[A-HJ-NPR-Z0-9]*[A-HJ-NPR-Z])[A-HJ-NPR-Z0-9]{17}\b/);if(v)o.v=v[0];
const k=T.match(/(?:odom[eè]tre|odometer|kilom[ée]trage|mileage)[^\d]{0,30}(\d[\d\s,. ]{0,9}\d)\s*(km|mi)?/i)||T.match(/\b(\d{1,3}(?:[\s,. ]\d{3})+|\d{3,6})\s*(km|mi)\b/i);if(k){o.k=n(k[1]);if(/mi/i.test(k[2]||""))o.mi=1}
const p=T.match(/(?:mise actuelle|offre actuelle|current bid|high bid|mise la plus haute|soumission courante|prix actuel|current price)[^\d]{0,30}(\d[\d\s,. ]*)/i);if(p)o.p=n(p[1]);
const l=T.match(/(?:emplacement|location|lieu|succursale|branch|yard)\s*:?\s*\n?\s*([^\n]{2,80})/i);if(l)o.l=l[1].trim();
const f=T.match(/\b(diesel|[ée]lectrique|electric|plug-in|hybride|hybrid)\b/i);if(f)o.f=f[1];
const b=T.match(/\b(manuelle|manual|automatique|automatic)\b/i);if(b)o.b=b[1];
for(const s of d.querySelectorAll('script[type="application/ld+json"]')){const e=(s.textContent||"").match(/"endDate"\s*:\s*"([^"]+)"/);if(e)o.e=e[1]}
const z="https://mxmoza.github.io/encheres-auto/#ajout="+btoa(unescape(encodeURIComponent(JSON.stringify(o)))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
if(!window.open(z,"_blank"))location.href=z})()
