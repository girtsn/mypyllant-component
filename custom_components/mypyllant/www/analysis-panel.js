// Vaillant local period analysis. Uses existing Recorder history only.
const VERSION = import.meta.url.match(/\/assets\/([^/]+)\//)?.[1] || "dev";
const TAG = "vaillant-boiler-monitor-" + VERSION.replace(/\./g, "-");
class VaillantAnalysis extends HTMLElement {
  constructor(){super();this.attachShadow({mode:"open"});}
  set hass(v){this._hass=v;if(this.isConnected&&!this._ready)this._render();const menu=this.shadowRoot.querySelector("ha-menu-button");if(menu)menu.hass=v;}
  set narrow(v){this._narrow=v;const menu=this.shadowRoot.querySelector("ha-menu-button");if(menu)menu.narrow=v;}
  connectedCallback(){if(this._hass&&!this._ready)this._render();}
  _el(tag,text){const node=document.createElement(tag);if(text!=null)node.textContent=text;return node;}
  _today(){const p=Object.fromEntries(new Intl.DateTimeFormat("en-CA",{timeZone:this._hass.config.time_zone,year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date()).map(x=>[x.type,x.value]));return p.year+"-"+p.month+"-"+p.day;}
  _render(){
    this._ready=true;const root=this.shadowRoot;root.replaceChildren();
    const style=this._el("style",":host{display:block;color:var(--primary-text-color);font-family:Roboto,Arial,sans-serif}main{max-width:1000px;margin:auto;padding:20px}header{display:flex;gap:12px;align-items:center}section{border:1px solid var(--divider-color);border-radius:12px;padding:18px;margin-top:12px}label{display:flex;flex-direction:column;gap:5px}input,button{font:inherit;padding:9px;border-radius:6px;border:1px solid var(--divider-color);color:var(--primary-text-color);background:var(--card-background-color)}button{cursor:pointer}button:disabled{opacity:.5;cursor:default}.dates{display:flex;flex-wrap:wrap;gap:12px}p{line-height:1.5}.status{overflow-wrap:anywhere}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:7px;border-bottom:1px solid var(--divider-color)}");
    const shell=this._el("main"),header=this._el("header"),menu=this._el("ha-menu-button");menu.hass=this._hass;menu.narrow=this._narrow;
    header.append(menu,this._el("h1","Vaillant Boiler Monitor"));shell.append(header);
    const section=this._el("section");section.append(this._el("h2","Local historical analysis"),this._el("p","Export existing Recorder energy statistics, boiler diagnostic measurements and the latest saved energy-quality reconciliation. This does not call Vaillant or modify statistics."));
    const today=this._today(),d=new Date(today+"T00:00:00Z");d.setUTCDate(d.getUTCDate()-6);
    const dates=this._el("div");dates.className="dates";this._inputs={};
    for(const [key,title,value] of [["start_date","First day",d.toISOString().slice(0,10)],["end_date","Last day (inclusive)",today]]){
      const label=this._el("label",title),input=this._el("input");input.type="date";input.max=today;input.value=value;this._inputs[key]=input;label.append(input);dates.append(label);
    }
    const actions=this._el("p");this._preview=this._el("button","Review period");this._download=this._el("button","Download JSON");this._preview.onclick=()=>this._run(false);this._download.onclick=()=>this._run(true);actions.append(this._preview,this._download);
    this._status=this._el("p");this._status.className="status";this._status.setAttribute("role","status");this._result=this._el("div");section.append(dates,actions,this._status,this._result,this._el("p","Missing data is never filled with zero. Latest quality results and current sensor states are not historical snapshots."));shell.append(section);root.append(style,shell);
  }
  async _run(download){
    if(this._busy)return;this._busy=true;this._status.textContent=download?"Preparing JSON export…":"Reading Recorder…";this._result.replaceChildren();
    const dates=Object.fromEntries(Object.entries(this._inputs).map(([k,v])=>[k,v.value]));const controls=[this._preview,this._download,...Object.values(this._inputs)];controls.forEach(x=>x.disabled=true);
    if(download)this._download.textContent="Preparing JSON export…";
    try{
      const data=await this._hass.callWS({type:"mypyllant/analysis_export",...dates});
      const ids=data.categorical_ids||[];delete data.categorical_ids;data.events={};
      if(ids.length){try{data.events=await this._hass.callWS({type:"history/history_during_period",start_time:data.period.start,end_time:data.period.observed_end_exclusive,entity_ids:ids,include_start_time_state:true,significant_changes_only:false,minimal_response:true,no_attributes:true});data.coverage.raw_history_status="fulfilled";}catch(e){data.coverage.raw_history_status="rejected";}}
      else data.coverage.raw_history_status="not_requested";
      this._result.append(this._el("p","Recorder resolution: "+data.period.resolution+" · "+data.entities.length+" sources"));
      const table=this._el("table"),head=this._el("tr");for(const label of ["Source","Unit","Statistic rows"])head.append(this._el("th",label));table.append(head);
      for(const row of data.entities){const tr=this._el("tr");for(const v of [row.name,row.unit||"—",data.coverage.statistic_rows[row.entity_id]??"—"])tr.append(this._el("td",v));table.append(tr);}
      this._result.append(table);
      for(const error of data.coverage.errors||[])this._result.append(this._el("p",error));
      if(download){const filename="vaillant_"+dates.start_date+"_to_"+dates.end_date+".json";const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"})),a=this._el("a");a.href=url;a.download=filename;document.body.append(a);try{a.click();}finally{a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}this._status.textContent="Download started: "+filename;}
      else this._status.textContent="Period loaded.";
    }catch(e){this._status.textContent=(download?"Export failed: ":"Could not load: ")+String(e?.message||e);}
    finally{this._busy=false;controls.forEach(x=>x.disabled=false);this._download.textContent="Download JSON";}
  }
}
if(!customElements.get(TAG))customElements.define(TAG,VaillantAnalysis);
