// Build the frontend first. Set CHROME_BIN to a Chromium executable on other platforms.
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { execFile } from 'node:child_process';

async function test() {
  const output = document.querySelector('output');
  const frame = document.querySelector('iframe');
  let page = frame.contentDocument, win = frame.contentWindow;
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const until = async predicate => {
    for (let attempt = 0; attempt < 180; attempt++) {
      if (predicate()) return;
      await wait(40);
    }
    throw Error('Timed out waiting for ' + predicate);
  };
  const button = label => [...page.querySelectorAll('button')].find(el => el.offsetWidth && el.textContent.trim() === label);
  let lastStep="start"; const click = async label => {lastStep=label; await until(()=>button(label)); button(label).click(); await wait(50); };
  const report = () => page.querySelector('article.case-report');
  const require = (ok,message) => { if (!ok) throw Error(message); };
  let release, fail = false;
  function fixtures() {
    win.fetch = async (url, options) => {
      if (url.endsWith('/assess')) return {ok:true,json:async()=>({verdict:'SAFE',risk_score:3,confidence:'MEDIUM',components:{rules:0,ml:5,company:null}, reasons:[{code:'WEBSITE_UNREACHABLE',signal:'company',message:'Company website could not be reached',points:0}]})};
      if (url.endsWith('/search/intelligence')) return {ok:true,json:async()=>({name:'Tata Motors',description:'Test result'})};
      return new Promise(resolve => {release=()=>resolve({ok:!fail,json:async()=>({company_name:'Test employer',job_title:'Analyst',checks:[{name:'Domain age',status:'unknown',detail:'No data'}]})})});
    };
  }
  try {
    await until(()=>button('Office role')); fixtures();
    await click('Office role'); await click('Run analysis　→');
    await until(()=>report() && release);
    require(report().innerText.includes('Checking…') && !report().innerText.includes('N/A'),'Pending records mislabeled');
    const time = report().innerText.match(/\d{4}-\d\d-\d\d [\d:]+ UTC/)[0];
    await wait(1400); release(); await until(()=>report().innerText.includes('Test employer'));
    require(report().innerText.includes('Low detected risk') && report().innerText.includes('N/A') && report().innerText.includes(time),'Completed record, verdict or timestamp');
    const summary = report().querySelector('summary'); summary.focus(); require(page.activeElement===summary,'Keyboard focus'); summary.click();
    require(report().innerText.includes('No data'),'Unknown check mislabeled');
    for (const width of [320,360,480,1280]) {
      frame.width=width; await wait(30);
      require(page.documentElement.scrollWidth<=page.documentElement.clientWidth,'Overflow at '+width);
      require(parseFloat(win.getComputedStyle(report().querySelector('dd')).fontSize)>=16,'Small result text');
    }
    page.documentElement.style.zoom='2'; frame.width=640; await wait(50);
    require(page.documentElement.scrollWidth<=page.documentElement.clientWidth,'Overflow at 200% zoom');
    page.documentElement.style.zoom='1';
    await click('History'); await click('View case'); require(page.querySelector('.tool-page article').innerText.includes(time),'Reopened time changed');
    frame.contentWindow.location.reload(); await wait(200); page=frame.contentDocument; win=frame.contentWindow; fixtures();
    await click('History'); await click('View case'); require(report().innerText.includes(time),'Reload time changed');
    await click('Analyzer'); await click('Fee request'); fail=true; release=null;
    await click('Run analysis　→'); await until(()=>release); release();
    await until(()=>button('Retry checks')); require(report().innerText.includes('Check unavailable')&&!report().innerText.includes('Test employer'),'Stale or mislabeled failure');
    fail=false; release=null; await click('Retry checks'); await until(()=>release); release(); await until(()=>report().innerText.includes('Test employer'));
    await click('Company search'); const input=page.querySelector('#employer');
    Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype,'value').set.call(input,'Tata Motors');input.dispatchEvent(new win.Event('input',{bubbles:true}));await click('Search');await until(()=>page.body.innerText.includes('Unverified suggestion'));
    output.textContent='PASS: pending, missing, failure, retry, verdict, timestamp, history reload, company search, layout and focus';
  } catch (error) { output.textContent='FAIL: '+lastStep+' '+error.message+' '+page.body.innerText.slice(0,350).replaceAll('\n',' '); }
}

const server = http.createServer((req,res)=>{
  if(req.url==='/test'){
    res.setHeader('Content-Type','text/html; charset=utf-8');
    res.end('<output>Waiting</output><script>'+test.toString()+'</script><iframe src="/" onload="if(!window.started){window.started=true;test()}"></iframe>');
    return;
  }
  const file=path.join('dist',req.url==='/'?'index.html':req.url);
  if(!fs.existsSync(file)){res.writeHead(404).end();return}
  res.setHeader('Content-Type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':'text/html');
  res.end(fs.readFileSync(file));
});
server.listen(0,'127.0.0.1',()=>{
  const profile=fs.mkdtempSync(path.join(os.tmpdir(),'jobguard-test-'));
  const executable=process.env.CHROME_BIN || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
  execFile(executable,['--headless','--disable-gpu','--user-data-dir='+profile,'--virtual-time-budget=30000','--dump-dom','http://127.0.0.1:'+server.address().port+'/test'],{timeout:45000,windowsHide:true},(error,html)=>{
    const result=html?.match(/<output>(.*?)<\/output>/)?.[1];
    console.log(result || error?.message || 'Test did not complete');
    process.exitCode=result?.startsWith('PASS:')?0:1;
    server.close();
    fs.rm(profile,{recursive:true,force:true,maxRetries:3},()=>{});
  });
});
