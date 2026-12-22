import ResultReport from './components/ResultReport';
import { displayTime, riskLabel } from './report-format';
import React, { useState } from 'react';
import { Activity, FileText, Search, Terminal, ShieldCheck } from 'lucide-react';
import JobAnalyzer, {
  type AssessmentResponse,
  type LegacyAnalysisResult,
  buildAssessmentSummary,
} from './components/JobAnalyzer';
import Chatbot from './components/Chatbot';
import OsintSearch from './components/OsintSearch';
import LiveTerminal from './components/LiveTerminal';
import { API_BASE_URL } from './config';

interface IntegrationHealth {
  status: 'configured' | 'not_configured' | 'last_error';
  message?: string;
}

const INTEGRATION_LABELS: Record<string, string> = {
  groq: 'GROQ',
  hugging_face: 'HUGGING FACE (DISABLED)',
  local_ml: 'LOCAL ML',
  virus_total: 'VIRUSTOTAL',
  whois: 'WHOIS',
  search: 'INTELLIGENCE SEARCH',
};

export default function App() {
  const [activeTab, setActiveTab] = useState('analyzer');
  const [history, setHistory] = useState(() => {
    const saved = localStorage.getItem('jg_history');
    return saved ? JSON.parse(saved) : [];
  });
  const [openedCase,setOpenedCase] = useState<string|null>(null);
  const [query,setQuery] = useState('');
  const [riskFilter,setRiskFilter] = useState('');
  const [dateFilter,setDateFilter] = useState('');
  const selected = history.find((entry:any)=>entry.id===openedCase);
  const visible = history.filter((entry:any)=>
    [entry.id,entry.title,entry.company].join(' ').toLowerCase().includes(query.toLowerCase()) &&
    (!riskFilter || riskLabel(entry.verdict)===riskFilter) &&
    (!dateFilter || displayTime(entry.timestamp).startsWith(dateFilter)));
  React.useEffect(()=>{window.scrollTo(0,0)},[activeTab,openedCase]);

  const [currentReport, setCurrentReport] = useState<Record<string, unknown> | null>(null);

  const [logs, setLogs] = useState<any[]>(() => [
    { id: '1', type: 'info', timestamp: new Date().toISOString(), message: 'JOBGUARD_CORE OS [VERSION 2.0.4] INITIALIZED.' },
    { id: '2', type: 'info', timestamp: new Date().toISOString(), message: 'INTEGRATION STATUS IS LOADED FROM BACKEND HEALTH.' },
  ]);

  React.useEffect(() => {
    const bc = new BroadcastChannel('jobguard_logs');
    bc.onmessage = (event) => {
      const newLog = {
        id: Date.now().toString(),
        timestamp: new Date().toISOString(),
        ...event.data
      };
      setLogs(prev => [...prev.slice(-100), newLog]);
    };
    return () => bc.close();
  }, []);

  React.useEffect(() => {
    if (activeTab !== 'terminal') return;

    let cancelled = false;
    const loadIntegrationStatus = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/health`);
        if (!response.ok) throw new Error('Health request failed');
        const health = await response.json() as { integrations?: Record<string, IntegrationHealth> };
        if (!health.integrations) throw new Error('Integration status missing');

        const timestamp = new Date().toISOString();
        const statusLogs = Object.entries(health.integrations).map(([name, integration]) => {
          const label = INTEGRATION_LABELS[name] || name.toUpperCase();
          const detail = integration.message ? ` — ${integration.message}` : '';
          const type = integration.status === 'configured'
            ? 'success'
            : integration.status === 'last_error' ? 'error' : 'warn';
          return {
            id: `integration-status-${name}`,
            timestamp,
            type,
            message: `${label}: ${integration.status.toUpperCase()}${detail}`,
          };
        });

        if (!cancelled) {
          setLogs((previous) => [
            ...previous.filter((log) => !log.id.startsWith('integration-status-')),
            ...statusLogs,
          ]);
        }
      } catch {
        if (!cancelled) {
          setLogs((previous) => [
            ...previous.filter((log) => log.id !== 'integration-status-error'),
            {
              id: 'integration-status-error',
              timestamp: new Date().toISOString(),
              type: 'error',
              message: 'Could not load live integration status from the backend.',
            },
          ]);
        }
      }
    };

    void loadIntegrationStatus();
    return () => {
      cancelled = true;
    };
  }, [activeTab]);

  const saveToHistory = (
    assessment: AssessmentResponse,
    legacyResult: LegacyAnalysisResult | null,
    jobUrl: string,
    caseId: string, timestamp: string, checkError: string, reviewed: boolean
  ) => {
    const newEntry = {
      id: caseId,
      timestamp, checkError, reviewed,
      report: {...legacyResult,...assessment,summary:buildAssessmentSummary(assessment)},
      company: legacyResult?.company_name || 'UNKNOWN',
      verdict: assessment.verdict,
      score: assessment.risk_score,
      url: jobUrl || 'N/A',
      location: legacyResult?.location,
      title: legacyResult?.job_title
    };
    const alreadyRecorded = history.some((entry: any) => entry.id === caseId);
    const updatedHistory = alreadyRecorded
      ? history.map((entry: any) => entry.id === caseId ? newEntry : entry)
      : [newEntry, ...history].slice(0, 50);
    setHistory(updatedHistory);
    try { localStorage.setItem('jg_history', JSON.stringify(updatedHistory)); } catch { /* Keep this session's history when browser storage is full. */ }
    setCurrentReport({
      company_name: legacyResult?.company_name || 'UNKNOWN',
      job_title: legacyResult?.job_title || 'Not specified',
      verdict: assessment.verdict,
      risk_score: assessment.risk_score,
      confidence: assessment.confidence,
      summary: buildAssessmentSummary(assessment),
      red_flags: legacyResult?.red_flags ?? [],
      green_flags: legacyResult?.green_flags ?? [],
      reasons: (assessment.reasons ?? []).map((reason) => reason.message).filter(Boolean),
    });
  };


  const tabs = [
    { id: 'analyzer', label: 'Analyzer', icon: FileText },
    { id: 'dashboard', label: 'History', icon: Activity },
    { id: 'search', label: 'Company search', icon: Search },
    { id: 'terminal', label: 'Terminal', icon: Terminal },
  ];
  return <div className="jg">
    <header className="mast"><div className="mast-inner">
      <button className="wordmark" onClick={() => setActiveTab('analyzer')}><ShieldCheck aria-hidden="true"/>JobGuard</button>
      <nav aria-label="Main navigation">{tabs.map(({id,label,icon: Icon}) => <button key={id} aria-current={activeTab===id?'page':undefined} onClick={() => {setOpenedCase(null);setActiveTab(id)}}><Icon size={17}/>{label}</button>)}</nav>
    </div></header>
    <main className="workspace">
      <div hidden={activeTab !== 'analyzer'}><JobAnalyzer onAnalysisComplete={saveToHistory} onReportClear={() => setCurrentReport(null)} /></div>
      {activeTab==='dashboard' && <section className="tool-page">
        <div className="section-head"><div><p className="kicker">Case files</p><h1>History</h1></div>
        {history.length>0 && <button className="secondary" onClick={() => {setHistory([]);localStorage.removeItem('jg_history')}}>Clear history</button>}</div>
        {selected?.report ? <><button className="secondary" onClick={()=>setOpenedCase(null)}>Back to history</button><ResultReport caseId={selected.id} timestamp={selected.timestamp} result={selected.report} checkError={selected.checkError} isFinalVerdict={!!selected.reviewed}/></> : <>
        {history.length>0 && <div className="history-filters"><label>Find a case<input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Company, role or case ID"/></label>
        <label>Detected risk<select value={riskFilter} onChange={e=>setRiskFilter(e.target.value)}><option value="">All risks</option>{['SAFE','SUSPICIOUS','LIKELY_SCAM'].map(v=><option key={v}>{riskLabel(v)}</option>)}</select></label>
        <label>Analysis date (UTC)<input type="date" value={dateFilter} onChange={e=>setDateFilter(e.target.value)}/></label></div>}
        {!visible.length?<p className="paper">{history.length?'No cases match these filters.':'Check a posting to start your history. Saved cases stay in this browser.'}</p>:
        <ul className="case-list">{visible.map((entry:any)=><li key={entry.id} className="paper">
          <div className="case-row"><h2>{entry.company}</h2><strong>{riskLabel(entry.verdict)}</strong></div>
          <p>{[entry.title,entry.location].filter(Boolean).join(' · ')}</p><p>{entry.url}</p>
          <p>{displayTime(entry.timestamp)} · Risk {entry.score ?? 'N/A'}/100</p><small>{entry.id}</small>
          {entry.report?<div><button className="secondary" onClick={()=>setOpenedCase(entry.id)}>View case</button></div>:<p>Summary only · full report was not stored.</p>}
        </li>)}</ul>}</>}
      </section>}
      {activeTab==='search' && <OsintSearch/>}
      {activeTab==='terminal' && <LiveTerminal logs={logs}/>}
    </main>
    <footer className="site-note">Results are risk indicators, not legal findings.</footer>
    <Chatbot currentReport={currentReport}/>
  </div>;
}
