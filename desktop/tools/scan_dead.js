const fs=require("fs");
const path=require("path");
const root=path.dirname(__dirname);
const src=fs.readFileSync(path.join(root,"backend","static","app.js"),"utf8");
const lines=src.split(/\r?\n/);
const defs=[];
lines.forEach((ln,i)=>{
  const m=ln.match(/^(?:async\s+)?function\s+([A-Za-z0-9_]+)\s*\(/);
  if(m) defs.push({name:m[1],line:i+1});
});
const uniq=[...new Map(defs.map(d=>[d.name,d])).values()];
const dead=[];
for(const d of uniq){
  const re=new RegExp("\\b"+d.name+"\\b","g");
  const cnt=(src.match(re)||[]).length;
  if(cnt<=1) dead.push({name:d.name,line:d.line});
}
console.log("total defs:",uniq.length,"candidate dead:",dead.length);
dead.forEach(d=>console.log(d.line,d.name));
