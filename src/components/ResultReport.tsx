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
  timestamp: string
): string {
  const verdict = result.verdict.toUpperCase();
  const classification =
    verdict === 'SAFE' ? 'REAL' :
      verdict === 'SUSPICIOUS' ? 'UNVERIFIED' :
        verdict === 'HIGH RISK' || verdict === 'LIKELY_SCAM' ? 'FAKE' : verdict;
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
  ].map(([label, value]) => `${label}: ${valueOrNA(value)}`);

  return [
    'HEADER',
    `Classification: ${classification}`,
    `Verdict: ${result.verdict}`,
    `Risk score: ${result.risk_score ?? result.fraud_score ?? 'N/A'}/100`,
    `Confidence: ${result.confidence ?? 'N/A'}`,
    `Available signals: ${signals.length ? signals.join(', ') : 'None'}`,
    `Case ID: ${caseId}`,
    `Timestamp: ${timestamp}`,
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
      : ['No sensor checks available.']),
  ].join('\n');
}

export default function ResultReport({
  result,
  caseId,
  timestamp,
  isFinalVerdict,
  checksLoading = false,
  checkError = '',
}: ResultReportProps) {
  const [copyStatus, setCopyStatus] = useState<'COPY ALL' | 'COPIED' | 'COPY FAILED'>('COPY ALL');
  const copyTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const verdict = result.verdict.toUpperCase();
  const classification =
    verdict === 'SAFE' ? 'REAL' :
      verdict === 'SUSPICIOUS' ? 'UNVERIFIED' :
        verdict === 'HIGH RISK' || verdict === 'LIKELY_SCAM' ? 'FAKE' : verdict;
  const accentText =
    verdict === 'SAFE' ? 'text-[#20663c]' :
      verdict === 'SUSPICIOUS' ? 'text-[#866019]' :
        verdict === 'HIGH RISK' || verdict === 'LIKELY_SCAM' ? 'text-[#aa3431]' : 'text-[#516557]';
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
    const text = buildReportText(result, caseId, timestamp);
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

  return (
    <article aria-label="Posting assessment" className="w-full min-w-0 overflow-hidden rounded-2xl border border-[#b9c6b6] border-t-2 bg-[#fffef7]">
      <header className="min-w-0 border-b border-[#b9c6b6] p-5 md:p-6">
        <div className="flex flex-col gap-5 md:flex-row md:items-start md:justify-between">
          <div className="min-w-0 break-words">
            <div className="mb-3 flex flex-wrap items-center gap-3">
              <span className={`bg-[#eff2e8] px-3 py-1 font-mono text-xs font-bold tracking-widest ${accentText}`}>
                {classification}
              </span>
              {isFinalVerdict && (
                <span className="font-mono text-[10px] font-bold text-[#20663c]">[ EVIDENCE REVIEWED ]</span>
              )}
            </div>
            <h2 className="break-words font-mono text-xl font-bold uppercase tracking-wider text-[#20392e]">
              {result.verdict}
            </h2>
          </div>
          <div className="flex flex-wrap items-start gap-5">
            <div>
              <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-[#516557]">Risk score</div>
              <div className="font-mono">
                <span className={`text-4xl font-bold ${accentText}`}>{riskScore}</span>
                <span className="ml-1 text-sm text-[#516557]">/100</span>
              </div>
            </div>
            <button
              type="button"
              onClick={copyAll}
              className="bg-[#e4e9da] px-3 py-2 font-mono text-[10px] font-bold tracking-widest text-[#20392e] transition-colors hover:text-black"
            >
              {copyStatus}
            </button>
          </div>
        </div>
        <div className="mt-5 grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="min-w-0 break-words">
            <div className="mb-2 font-mono text-[10px] uppercase tracking-widest text-[#516557]">Confidence</div>
            <p className="font-mono text-xs text-[#20392e]">{result.confidence ?? 'N/A'}</p>
          </div>
          <div className="min-w-0">
            <div className="mb-2 font-mono text-[10px] uppercase tracking-widest text-[#516557]">Available signals</div>
            <div className="flex flex-wrap gap-x-3 gap-y-1">
              {signals.length ? signals.map((signal) => (
                <span key={signal} className={`break-words font-mono text-[10px] uppercase ${accentText}`}>{signal}</span>
              )) : <span className="font-mono text-xs text-[#516557]">None available.</span>}
            </div>
          </div>
          <div className="min-w-0 break-words">
            <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-[#516557]">Case ID</div>
            <p className="break-words font-mono text-xs text-[#20392e]">{caseId}</p>
          </div>
          <div className="min-w-0 break-words">
            <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-[#516557]">Timestamp</div>
            <p className="break-words font-mono text-xs text-[#20392e]">{timestamp}</p>
          </div>
        </div>
      </header>

      <section className="min-w-0 border-b border-[#b9c6b6] p-5 md:p-6">
        <h3 className={`mb-3 font-mono text-xs uppercase tracking-widest ${accentText}`}>Summary</h3>
        <p className="break-words whitespace-pre-line font-mono text-xs leading-relaxed text-[#516557]">
          {valueOrNA(result.summary)}
        </p>
      </section>

      <section className="min-w-0 border-b border-[#b9c6b6] p-5 md:p-6">
        <h3 className={`mb-4 font-mono text-xs uppercase tracking-widest ${accentText}`}>Case file records</h3>
        <dl className="grid min-w-0 grid-cols-1 gap-x-8 sm:grid-cols-2">
          {records.map(([label, value]) => (
            <div key={label} className="min-w-0 border-b border-[#b9c6b6]/50 py-3">
              <dt className="mb-1 font-mono text-[10px] uppercase tracking-widest text-[#516557]">{label}</dt>
              <dd className="break-words font-mono text-xs text-[#20392e]">{valueOrNA(value)}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="min-w-0 border-b border-[#b9c6b6] p-5 md:p-6">
        <h3 className={`mb-4 font-mono text-xs uppercase tracking-widest ${accentText}`}>Assessment reasons</h3>
        <div className="space-y-3">
          {reasons.length ? reasons.map((reason, index) => (
            <div key={`${reason.signal ?? 'signal'}-${reason.code ?? 'code'}-${index}`} className="min-w-0 border-b border-[#b9c6b6]/50 pb-3 last:border-0">
              <div className={`break-words font-mono text-[10px] font-bold uppercase tracking-wider ${accentText}`}>
                {reason.signal ?? 'N/A'} · {reason.code ?? 'N/A'}
              </div>
              <p className="break-words font-mono text-xs leading-relaxed text-[#516557]">
                {reason.message ?? 'N/A'}
              </p>
              {!!reason.evidence?.trim() && (
                <p className="mt-1 break-words font-mono text-[10px] text-[#516557]">
                  Matched: "{reason.evidence}"
                </p>
              )}
              {reason.points !== undefined && (
                <p className={`mt-1 font-mono text-[10px] ${accentText}`}>{reason.points} pts</p>
              )}
            </div>
          )) : <p className="font-mono text-xs text-[#516557]">No risk reasons were reported.</p>}
        </div>
        {!!result.red_flags?.length && (
          <div className="mt-4">
            <h4 className="mb-2 font-mono text-[10px] uppercase tracking-widest text-[#aa3431]">Red flags</h4>
            <ul className="list-inside list-disc space-y-1 font-mono text-xs text-[#516557]">
              {result.red_flags.map((flag, index) => <li key={`${flag}-${index}`} className="break-words">{flag}</li>)}
            </ul>
          </div>
        )}
        {!!result.green_flags?.length && (
          <div className="mt-4">
            <h4 className="mb-2 font-mono text-[10px] uppercase tracking-widest text-[#20663c]">Green flags</h4>
            <ul className="list-inside list-disc space-y-1 font-mono text-xs text-[#516557]">
              {result.green_flags.map((flag, index) => <li key={`${flag}-${index}`} className="break-words">{flag}</li>)}
            </ul>
          </div>
        )}
      </section>

      <section className="min-w-0 p-5 md:p-6">
        <h3 className={`mb-4 font-mono text-xs uppercase tracking-widest ${accentText}`}>Sensor pipeline</h3>
        {checksLoading && (
          <p className="mb-3 break-words font-mono text-xs text-[#516557]">Running existing display-only checks...</p>
        )}
        {checkError && <p className="mb-3 break-words font-mono text-xs text-[#866019]">{checkError}</p>}
        <div className="space-y-3">
          {(result.checks ?? []).map((check, index) => (
            <div key={`${check.name}-${index}`} className="min-w-0 border-b border-[#b9c6b6]/50 pb-3 last:border-0">
              <div className="mb-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                <span className="break-words font-mono text-[10px] uppercase text-[#516557]">{check.name}</span>
                <span className={`font-mono text-[9px] font-bold uppercase ${
                  check.status === 'pass' ? 'text-[#20663c]' :
                    check.status === 'fail' ? 'text-[#aa3431]' : 'text-[#516557]'
                }`}>[{check.status}]</span>
              </div>
              <p className="break-words whitespace-pre-line font-mono text-[11px] leading-relaxed text-[#516557]">
                {check.detail}
              </p>
            </div>
          ))}
          {!checksLoading && !checkError && !result.checks?.length && (
            <p className="font-mono text-xs text-[#516557]">No sensor checks available.</p>
          )}
        </div>
      </section>
    </article>
  );
}
