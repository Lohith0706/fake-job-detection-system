import { displayTime, recordValue, riskLabel } from '../report-format';
import { useEffect, useRef, useState } from 'react';
import type { AssessmentResponse, LegacyAnalysisResult } from './JobAnalyzer';

export type ResultReportData = Omit<AssessmentResponse, 'reasons'> &
  Omit<Partial<LegacyAnalysisResult>, 'verdict'> & {
    available_signals?: string[];
    website?: string;
    reasons?: Array<
      NonNullable<AssessmentResponse['reasons']>[number] & { evidence?: string }
    >;
  };

interface ResultReportProps {
  result: ResultReportData;
  caseId: string;
  timestamp: string;
  isFinalVerdict: boolean;
  checksLoading?: boolean;
  checkError?: string;
  retry?: () => void;
}

const availableSignalsFor = (result: ResultReportData) =>
  result.available_signals ??
  Object.entries(result.components)
    .filter(([, score]) => score !== null)
    .map(([signal]) => signal);

const valueOrNA = (value?: string | null) => value?.trim() || 'N/A';

export function buildReportText(
  result: ResultReportData,
  caseId: string,
  timestamp: string, loading = false, error = ''
): string {
  const verdict = result.verdict.toUpperCase();
  const classification = riskLabel(verdict);
  const signals = availableSignalsFor(result);
  const checks = result.checks ?? [];
  const reasons = result.reasons ?? [];
  const recordLines = [
    ['Company', result.company_name],
    ['Role', result.job_title],
    ['Pay', result.salary],
    ['Location', result.location],
    ['Mail', result.contact_email],
    ['Website', result.website || result.company_website],
  ].map(([label, value]) => `${label}: ${recordValue(value,loading,error)}`);

  return [
    'HEADER',
    `Classification: ${classification}`,
    'Employer legitimacy has not been established.',
    `Risk score: ${result.risk_score ?? result.fraud_score ?? 'N/A'}/100`,
    `Confidence: ${result.confidence ?? 'N/A'}`,
    `Available signals: ${signals.length ? signals.join(', ') : 'None'}`,
    `Case ID: ${caseId}`,
    `Timestamp: ${displayTime(timestamp)}`,
    '',
    'SUMMARY',
    valueOrNA(result.summary),
    '',
    'CASE FILE RECORDS',
    ...recordLines,
    '',
    'ASSESSMENT REASONS',
    ...(reasons.length
      ? reasons.map((reason) =>
        `${reason.signal ?? 'N/A'} · ${reason.code ?? 'N/A'}: ${reason.message ?? 'N/A'} (${reason.points ?? 'N/A'} pts)${reason.evidence?.trim() ? `\nMatched: "${reason.evidence}"` : ''}`
        )
      : ['No risk reasons were reported.']),
    ...(result.red_flags?.length
      ? ['', 'Red flags', ...result.red_flags.map((flag) => `- ${flag}`)]
      : []),
    ...(result.green_flags?.length
      ? ['', 'Green flags', ...result.green_flags.map((flag) => `- ${flag}`)]
      : []),
    '',
    'SENSOR PIPELINE',
    ...(checks.length
      ? checks.map((check) => `${check.name} [${check.status}]: ${check.detail}`)
      : [loading?'Checks pending':error||'No sensor checks available.']),
  ].join('\n');
}

export default function ResultReport({
  result,
  caseId,
  timestamp,
  isFinalVerdict,
  checksLoading = false,
  checkError = '', retry,
}: ResultReportProps) {
  const [copyStatus, setCopyStatus] = useState<'COPY ALL' | 'COPIED' | 'COPY FAILED'>('COPY ALL');
  const copyTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const verdict = result.verdict.toUpperCase();
  const classification = riskLabel(verdict);
  const riskScore = result.risk_score ?? result.fraud_score ?? 'N/A';
  const signals = availableSignalsFor(result);
  const reasons = result.reasons ?? [];
  const records = [
    ['Company', result.company_name],
    ['Role', result.job_title],
    ['Pay', result.salary],
    ['Location', result.location],
    ['Mail', result.contact_email],
    ['Website', result.website || result.company_website],
  ];

  useEffect(() => () => {
    if (copyTimer.current) clearTimeout(copyTimer.current);
  }, []);

  const copyAll = async () => {
    const text = buildReportText(result, caseId, timestamp, checksLoading, checkError);
    try {
      if (navigator.clipboard?.writeText) {
        try {
          await navigator.clipboard.writeText(text);
        } catch {
          const textarea = document.createElement('textarea');
          textarea.value = text;
          textarea.setAttribute('readonly', '');
          textarea.style.position = 'fixed';
          textarea.style.left = '-9999px';
          document.body.appendChild(textarea);
          textarea.select();
          const copied = document.execCommand('copy');
          textarea.remove();
          if (!copied) throw new Error('Clipboard copy failed');
        }
      } else {
        const textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.setAttribute('readonly', '');
        textarea.style.position = 'fixed';
        textarea.style.left = '-9999px';
        document.body.appendChild(textarea);
        textarea.select();
        const copied = document.execCommand('copy');
        textarea.remove();
        if (!copied) throw new Error('Clipboard copy failed');
      }
      setCopyStatus('COPIED');
    } catch {
      setCopyStatus('COPY FAILED');
    }

    if (copyTimer.current) clearTimeout(copyTimer.current);
    copyTimer.current = setTimeout(() => setCopyStatus('COPY ALL'), 2000);
  };

  const unknown = (result.checks ?? []).filter(check=>check.status==='unknown').length;
  function renderReason(reason: typeof reasons[number], index: number) {
    return <li key={index}><b>{reason.message || reason.code}</b>{reason.evidence && <blockquote>“{reason.evidence}”</blockquote>}
      <small>{reason.signal} · {reason.code}{reason.points!=null?' · '+Number(reason.points.toFixed(1))+' points':''}</small></li>;
  }
  return <article className="case-report" aria-label="Posting assessment">
    <header className="case-cover"><div className="report-tag">Posting assessment {isFinalVerdict && '· Evidence reviewed'}</div>
      <h1>{classification}</h1><div className="score-line"><strong>{riskScore}<small>/100 risk</small></strong><span>Score confidence · {result.confidence || 'Not available'}</span></div>
      <p>This estimates risk from the available signals. Employer identity and the vacancy still need independent confirmation.</p>
      <p role="status">{checksLoading?'Checking employer details and supporting evidence…':checkError || (result.checks?.length?unknown+' of '+result.checks.length+' supporting checks returned no data.':'No supporting checks reported.')}</p>
      {checkError && retry && <button className="secondary" onClick={retry}>Retry checks</button>}
    </header>
    <section><h2>Why this result?</h2>{reasons.length?<ol>{reasons.slice(0,3).map(renderReason)}</ol>:<p>No specific risk reasons were reported.</p>}
    <div className="next-step"><b>Next step</b><p>{verdict==='LIKELY_SCAM'?'Pause before paying or sharing documents. Contact the employer through its independently listed careers page.':verdict==='SUSPICIOUS'?'Ask for the official vacancy link and confirm the recruiter through the employer’s published contact channel.':'Find the same role on the employer’s own careers page before sharing personal information.'}</p></div></section>
    <section><h2>Case details</h2><dl>{records.map(([key,value])=><div key={key}><dt>{key}</dt><dd>{recordValue(value,checksLoading,checkError)}</dd></div>)}
      <div><dt>Case ID</dt><dd>{caseId}</dd></div><div><dt>Analysis time</dt><dd>{displayTime(timestamp)}</dd></div></dl></section>
    <details><summary>Full evidence and technical checks</summary><p>{result.summary}</p><p><b>Available signals</b> · {signals.join(', ') || 'None'}</p>
      {reasons.length>0 && <ol>{reasons.map(renderReason)}</ol>}
      {[result.red_flags,result.green_flags].map((flags,i)=>flags?.length?<div key={i}><h3>{i?'Reassuring details':'Warning signs'}</h3><ul>{flags.map((flag,j)=><li key={j}>{flag}</li>)}</ul></div>:null)}
      {(result.checks||[]).map((check,i)=><div className="sensor-row" key={i}><b>{check.name}</b><span>{check.status==='unknown'?'No data':check.status==='pass'?'Passed':'Flagged'}</span><p>{check.detail}</p></div>)}
      {(checksLoading||checkError)&&<p>{checkError||'Checks pending…'}</p>}</details>
    <footer><button className="secondary" onClick={copyAll}>{copyStatus}</button></footer>
  </article>;
}
