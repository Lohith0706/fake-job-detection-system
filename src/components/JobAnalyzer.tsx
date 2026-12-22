import React, { useState, useRef } from 'react';
import { Shield, AlertTriangle, XCircle, Loader2, ChevronRight, ClipboardCheck } from 'lucide-react';
import { motion } from 'motion/react';
import { API_BASE_URL } from '../config';
import { riskLabel } from '../report-format';
import ResultReport, { type ResultReportData } from './ResultReport';

export interface Check {
  name: string;
  status: 'pass' | 'fail' | 'unknown';
  detail: string;
}

export interface AssessmentReason {
  signal?: string;
  code?: string;
  message?: string;
  points?: number;
  evidence?: string;
}

export interface AssessmentResponse {
  risk_score: number;
  verdict: 'SAFE' | 'SUSPICIOUS' | 'LIKELY_SCAM';
  confidence?: 'LOW' | 'MEDIUM' | 'HIGH';
  available_signals?: string[];
  reasons?: AssessmentReason[];
  components: Record<string, number | null>;
  weights_used: Record<string, number>;
}

export function buildAssessmentSummary(assessment: AssessmentResponse): string {
  const verdict = assessment.verdict === 'LIKELY_SCAM' ? 'LIKELY SCAM' : assessment.verdict;
  const signalScores = Object.entries(assessment.components)
    .filter(([, score]) => score !== null)
    .map(([name, score]) => `${name.toUpperCase()} ${Math.round(score as number)}/100`);
  const findings = (assessment.reasons ?? [])
    .map((reason) => reason.message?.trim())
    .filter((message): message is string => Boolean(message))
    .slice(0, 2);

  return [
    `Detected risk: ${riskLabel(assessment.verdict)} (${assessment.risk_score}/100).`,
    signalScores.length ? `Individual signal scores: ${signalScores.join('; ')}.` : '',
    findings.length ? `Key findings: ${findings.join('; ')}.` : '',
  ].filter(Boolean).join(' ');
}

function extractJobUrl(text: string): string {
  const match = text.match(/\bhttps?:\/\/[^\s<>"'`]+/i);
  return match?.[0].replace(/[),.;!?]+$/, '') ?? '';
}

export interface LegacyAnalysisResult {
  verdict: string;
  fraud_score: number;
  checks: Check[];
  red_flags: string[];
  green_flags: string[];
  summary: string;
  company_name?: string;
  job_title?: string;
  salary?: string;
  location?: string;
  contact_email?: string;
  company_website?: string;
  website?: string;
}

const examples = [
  "Company: Infosys Limited\nRole: Systems Engineer (Trainee)\nLocation: Pune, Maharashtra (Hybrid)\nSalary: ₹3.6 LPA - ₹4.5 LPA\n\nInfosys is seeking Systems Engineers to join our enterprise solutions team. As an SE, you will work alongside senior developers to build scalable software solutions for our global Fortune 500 clients.\n\nKey Responsibilities:\n- Participate in the full software development lifecycle (SDLC)\n- Write clean, maintainable code in Java or Python\n- Assist in unit testing and bug fixing\n- Collaborate with cross-functional teams using Agile methodologies\n\nMandatory Qualifications:\n- B.E./B.Tech/M.E./M.Tech graduated in 2023 or 2024\n- Minimum 60% or 6.0 CGPA throughout academics\n- Strong foundation in object-oriented programming and datastructures\n- Excellent communication skills\n\nOur campus is located at Rajiv Gandhi Infotech Park, Hinjawadi, Pune, Maharashtra 411057, India.\n\nHow to Apply:\nPlease submit your application exclusively through the Infosys Career portal at https://careers.infosys.com. We do not charge any fees for recruitment. Any communication from email addresses not ending in '@infosys.com' should be considered fraudulent.",
  "Company: Alpha Global Services\nRole: Client Success Manager\nLocation: Work From Home (Pan India)\nSalary: Best in Industry\n\nWe are hiring immediate joiners for our BPO center. Minimum 12th pass required. Both freshers and experienced candidates can apply. \n\nYour job will be to handle incoming queries from international clients and manage day-to-day backend operations on our CRM. \n\nWe offer competitive pay, performance bonuses, and a flexible work environment. This is a massive opportunity for growth in a fast-paced environment.\n\nIf you are interested, please send your resume to our private inbox to schedule a Zoom interview round.",
  "Company: Global Earn Network India Pvt Ltd\nRole: Data Entry Specialist / WFH Typist\nLocation: 100% Work From Home (Anywhere in India)\nSalary: ₹45,000 - ₹65,000 per month\n\nURGENT HIRING FOR FRESHERS! NO EXPERIENCE REQUIRED!\n\nWe are hiring 500+ candidates for simple copy-paste and data entry work. You can work from your mobile phone 2-3 hours a day and earn up to ₹2,000 daily! \n\nRequirements:\n- Must have a smartphone or laptop\n- Basic English reading skills\n- 12th pass minimum\n\nHow to apply:\nDo not reply here. Send your Aadhar Card photo and Bank Details directly to our HR on WhatsApp: +91-9876543210 or email us at globalearnhr.2024@gmail.com.\n\nNote: To activate your employee ID and receive your free company laptop, a refundable registration fee of ₹1,499 must be paid via Google Pay after document verification."
];

export default function JobAnalyzer({
  onAnalysisComplete,
  onReportClear,
}: {
  onAnalysisComplete?: (
    assessment: AssessmentResponse,
    legacyResult: LegacyAnalysisResult | null,
    url: string,
    caseId: string, timestamp: string, checkError: string, reviewed: boolean
  ) => void;
  onReportClear?: () => void;
}) {
  const postingRef = useRef<HTMLTextAreaElement>(null);
  const [pasteHint,setPasteHint] = useState('');
  const [jobText, setJobText] = useState('');
  const [jobUrl, setJobUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [assessment, setAssessment] = useState<AssessmentResponse | null>(null);
  const [legacyResult, setLegacyResult] = useState<LegacyAnalysisResult | null>(null);
  const [legacyChecksLoading, setLegacyChecksLoading] = useState(false);
  const [legacyCheckError, setLegacyCheckError] = useState('');
  
  // New States for Verification Request System
  const [evidenceInputs, setEvidenceInputs] = useState<Record<string, string>>({});
  const [reloading, setReloading] = useState(false);
  const [isFinalVerdict, setIsFinalVerdict] = useState(false);
  const timestampRef = useRef('');
  const [evidenceError,setEvidenceError] = useState('');
  const caseIdRef = useRef('');

  const emitLog = (type: 'info' | 'warn' | 'error' | 'success' | 'debug', message: string) => {
    const bc = new BroadcastChannel('jobguard_logs');
    bc.postMessage({ type, message, timestamp: new Date().toISOString() });
    bc.close();
  };

  const loadChecks = async (assessed: AssessmentResponse, submittedUrl: string) => {
      setLegacyChecksLoading(true);
      setLegacyCheckError('');
      let checkError = '';
      let legacy: LegacyAnalysisResult | null = null;
      try {
        const checksResponse = await fetch(`${API_BASE_URL}/analyze`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            job_text: jobText,
            job_url: submittedUrl,
          }),
        });
        if (!checksResponse.ok) {
          throw new Error(`Display checks request failed with status ${checksResponse.status}`);
        }
        legacy = (await checksResponse.json()) as LegacyAnalysisResult;
        setLegacyResult(legacy);
      } catch {
        checkError = 'Employer details and supporting checks could not be loaded.';
        setLegacyCheckError(checkError);
      }

      onAnalysisComplete?.(assessed, legacy, submittedUrl, caseIdRef.current,timestampRef.current,checkError,false);
      setLegacyChecksLoading(false);
  };

  const handleAnalyze = async () => {
    if (!jobText.trim() || /^https?:\/\/\S+$/i.test(jobText.trim())) {
      setError('Paste a job description to assess it. A URL alone is not enough.');
      return;
    }

    const submittedUrl = extractJobUrl(jobText);
    setJobUrl(submittedUrl);

    setLoading(true);
    onReportClear?.();
    setError('');
    setAssessment(null);
    setLegacyResult(null);
    setLegacyCheckError('');
    setLegacyChecksLoading(true);
    setEvidenceError('');
    setIsFinalVerdict(false);
    setEvidenceInputs({});

    emitLog('info', `PHASE_1: INITIATING MULTI-SENSOR ANALYSIS FOR TARGET...`);

    try {
      const assessResponse = await fetch(`${API_BASE_URL}/assess`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: '',
          description: jobText.trim(),
          source_url: submittedUrl || undefined,
        }),
      });
      if (!assessResponse.ok) {
        throw new Error(`Assessment request failed with status ${assessResponse.status}`);
      }

      const assessed = (await assessResponse.json()) as AssessmentResponse;
      caseIdRef.current = "CASE-" + crypto.randomUUID();
      timestampRef.current = new Date().toISOString();
      setAssessment(assessed);
      emitLog('success', 'JOB ASSESSMENT COMPLETED.');

      await loadChecks(assessed,submittedUrl);
    } catch {
      emitLog('error', 'ASSESSMENT FAILED. The service may be busy.');
      setError("We couldn't assess this posting; the service is busy, try again.");
    } finally {
      setLoading(false);
      setLegacyChecksLoading(false);
    }
  };

  const handleReanalyze = async () => {
    const hasAnyInput = Object.values(evidenceInputs).some(val => (val as string).trim().length > 0);
    if (!hasAnyInput) {
      setEvidenceError('Add at least one supporting detail before requesting review.');
      emitLog('error', 'INSUFFICIENT_DATA: Provide at least one verification input to proceed');
      return;
    }

    setEvidenceError('');
    setReloading(true);
    emitLog('info', 'FINAL_VERDICT_PROTOCOL: PROCESSING NEW EVIDENCE...');

    try {
      const res = await fetch(`${API_BASE_URL}/reanalyze`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          job_text: jobText, 
          job_url: jobUrl,
          evidence: evidenceInputs,
          company_name: legacyResult?.company_name,
          job_title: legacyResult?.job_title,
          salary: legacyResult?.salary,
          location: legacyResult?.location,
          contact_email: legacyResult?.contact_email,
          company_website: legacyResult?.company_website,
        })
      });
      
      if (!res.ok) throw new Error('Reanalysis failed');
      const data = await res.json();

      if (data.available === false || data.verdict === 'UNAVAILABLE') {
        setEvidenceError(data.summary || 'Evidence review is temporarily unavailable.');
        return;
      }

      const evidenceScore = Math.max(0, Math.min(100, Number(data.fraud_score) || 0));
      const finalVerdict: AssessmentResponse['verdict'] =
        data.verdict === 'SAFE' ? 'SAFE' :
          data.verdict === 'SUSPICIOUS' ? 'SUSPICIOUS' :
            data.verdict === 'HIGH RISK' || data.verdict === 'LIKELY_SCAM' ? 'LIKELY_SCAM' :
              evidenceScore <= 34 ? 'SAFE' : evidenceScore <= 64 ? 'SUSPICIOUS' : 'LIKELY_SCAM';
      const finalAssessment: AssessmentResponse = {
        risk_score: evidenceScore,
        verdict: finalVerdict,
        available_signals: ['evidence_review'],
        reasons: (Array.isArray(data.red_flags) ? data.red_flags : []).map((message: string) => ({
          signal: 'evidence_review',
          code: 'EVIDENCE_REVIEW',
          message,
        })),
        components: { evidence_review: evidenceScore },
        weights_used: { evidence_review: 1 },
      };
      const finalResult = data as LegacyAnalysisResult;

      setAssessment(finalAssessment);
      setLegacyResult(finalResult);
      setIsFinalVerdict(true);
      setLegacyCheckError('');
      onAnalysisComplete?.(finalAssessment, finalResult, jobUrl, caseIdRef.current,timestampRef.current,'',true);
      emitLog('success', 'INVESTIGATION_CLOSED: FINAL_VERDICT_ESTABLISHED.');
      
      // Scroll to top to show final result
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      setEvidenceError('Evidence review failed. Please try again.');
      emitLog('error', 'SYSTEM_FAILURE during evidence reprocessed.');
    } finally {
      setReloading(false);
    }
  };

  const getRequestedItems = () => {
    const items = [];
    const checks = legacyResult?.checks || [];
    
    const mcaFailed = checks.some(c => c.name.includes('MCA') && c.status === 'fail');
    const emailFailed = checks.some(c => c.name.includes('Email') && c.status === 'fail');
    const domainFailed = checks.some(c => c.name.includes('Domain') && c.status === 'fail');
    const aiFailed = checks.some(c => (c.name.includes('AI Pattern') || c.name.includes('Ensemble')) && c.status === 'fail');
    const salaryFailed = checks.some(c => c.name.includes('Salary') && c.status === 'fail');
    
    if (mcaFailed) {
      items.push({ id: 'cin', label: 'Company CIN number (Find at mca.gov.in)', placeholder: 'U12345KA2023PTC123456' });
      items.push({ id: 'linkedin', label: 'Screenshot/Link of company LinkedIn page', placeholder: 'linkedin.com/company/example' });
    }
    if (emailFailed) {
      items.push({ id: 'website', label: 'Official company website URL', placeholder: 'https://corporate-site.com' });
      items.push({ id: 'email_comm', label: 'Any official email communication received', placeholder: 'Paste email headers or content here' });
    }
    if (domainFailed) {
      items.push({ id: 'cert', label: 'Company registration certificate', placeholder: 'Paste certificate details or description' });
      items.push({ id: 'offer', label: 'Any official offer letter details', placeholder: 'Document ID or signature details' });
    }
    if (salaryFailed) {
      items.push({ id: 'role_exp', label: 'Industry role and years of experience', placeholder: 'e.g. Senior Backend, 5 years' });
      items.push({ id: 'location_input', label: 'Specific office location verification', placeholder: 'e.g. Building Name, Sector' });
    }
    if (aiFailed) {
      items.push({ id: 'orig_url', label: 'Full original job posting URL', placeholder: 'Original site link' });
      items.push({ id: 'recruiter', label: 'Recruiter name and phone number', placeholder: 'Name/Phone from WhatsApp or call' });
    }

    // Default items if score is suspicious but no specific failures (e.g. salary high)
    if (items.length === 0) {
      items.push({ id: 'role_exp', label: 'Industry role and years of experience', placeholder: 'e.g. Senior Backend, 5 years' });
      items.push({ id: 'location_input', label: 'Job Location Verification', placeholder: 'Specific office floor/building' });
    }

    return items;
  };

  if (!assessment) {

    const fill = (index: number) => {
      setJobText(examples[index]); setPasteHint(''); setError(''); postingRef.current?.focus();
    };
    const paste = async () => {
      try {
        const text = await navigator.clipboard.readText();
        if (!text) throw Error();
        const field = postingRef.current;
        if (field) setJobText(field.value.slice(0,field.selectionStart)+text+field.value.slice(field.selectionEnd));
        setPasteHint('');
      } catch { setPasteHint('Paste directly into the posting box.'); }
      postingRef.current?.focus();
    };
    return <section className="desk">
      <div className="opening"><p className="kicker">First impression</p><h1>Check a <em>job offer</em></h1>
        <p className="lead">Review a job offer before you send money, documents or a reply.</p>

      </div>
      <form className="posting-card" onSubmit={e=>{e.preventDefault();if(!loading)void handleAnalyze()}}>
        <div className="case-row"><label htmlFor="posting">Job posting</label><button type="button" className="paste" disabled={loading} onClick={paste}>Paste</button></div>
        <textarea ref={postingRef} id="posting" value={jobText} onChange={e=>{setJobText(e.target.value);setPasteHint('')}} disabled={loading} placeholder="Paste the posting here…" />
        {pasteHint && <p role="status">{pasteHint}</p>}{error && <p role="alert">{error}</p>}
        <p className="intake-note">Submitting sends this posting to JobGuard. Case history stays in this browser.</p>
        <div className="run-row">{jobText && <button type="button" disabled={loading} onClick={()=>{setJobText('');postingRef.current?.focus()}}>Clear</button>}
          <button className="run" disabled={loading}>{loading?'Checking posting…':'Run analysis　→'}</button></div>
      </form>
      <div className="sample-shelf"><p>Load a sample posting</p><div>{['Office role','Unclear offer','Fee request'].map((label,i)=><button key={label} disabled={loading} onClick={()=>fill(i)}>{label}</button>)}</div></div>
    </section>;
  }

  const caseId = caseIdRef.current;
  const timestamp = timestampRef.current;
  const reportResult: ResultReportData = {
    ...assessment,
    ...legacyResult,
    verdict: assessment.verdict,
    summary: buildAssessmentSummary(assessment),
    available_signals: assessment.available_signals ?? Object.entries(assessment.components)
      .filter(([, score]) => score !== null)
      .map(([signal]) => signal),
  };

  return (
    <div className="w-full max-w-6xl mx-auto animate-in fade-in duration-500 pb-20">
      <ResultReport
        result={reportResult}
        caseId={caseId}
        timestamp={timestamp}
        isFinalVerdict={isFinalVerdict}
        checksLoading={legacyChecksLoading}
        checkError={legacyCheckError}
        retry={reloading?undefined:()=>void loadChecks(assessment,jobUrl)}
      />

      {/* NEW: Verification Request System */}
      {assessment.verdict === 'SUSPICIOUS' && !isFinalVerdict && !legacyChecksLoading && (
        <motion.div 
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="w-full mt-8 bg-[#fffef7] border border-[#866019] border-l-4 rounded-2xl p-8 shadow-[0_0_20px_rgba(245,158,11,0.1)]"
        >
          <div className="flex items-center gap-3 text-[#866019] font-mono font-bold text-lg mb-4">
            <ClipboardCheck className="w-6 h-6" />
            Additional verification
          </div>
          
          <p className="font-mono text-[#516557] text-sm leading-relaxed mb-8 max-w-3xl">
            Our sensors have flagged this posting as <span className="text-[#866019]">SUSPICIOUS</span>. 
            Confidence is insufficient for a final verdict. 
            Submit additional evidence to complete the investigation.
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
            {getRequestedItems().map((item) => (
              <div key={item.id} className="space-y-2">
                <label htmlFor={item.id} className="block text-xs font-mono text-[#866019] uppercase tracking-wider">
                  [ ] {item.label}
                </label>
                <input
                  id={item.id} type="text"
                  value={evidenceInputs[item.id] || ''}
                  onChange={(e) => setEvidenceInputs({...evidenceInputs, [item.id]: e.target.value})}
                  placeholder={item.placeholder}
                  className="w-full bg-[#eff2e8] border border-[#b9c6b6] focus:border-[#866019] p-3 text-sm font-mono text-[#20392e] outline-none transition-colors"
                />
              </div>
            ))}
          </div>

          <div className="mt-10 flex flex-col items-center">
            <button
              onClick={handleReanalyze}
              disabled={reloading}
              className="w-full md:w-auto px-6 md:px-12 py-4 bg-[#866019] hover:brightness-110 text-white font-bold text-xs md:text-sm font-mono tracking-widest uppercase transition-all disabled:opacity-50"
            >
              {reloading ? (
                <span className="flex items-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin text-black" />
                  REANALYZING_EVIDENCE...
                </span>
              ) : (
                'Review with evidence'
              )}
            </button>
            <p className="mt-3 text-[10px] font-mono text-[#516557]">
              The revised verdict will appear in this case file.
            </p>
            {evidenceError && (
              <p className="mt-3 text-xs font-mono text-[#866019]" role="alert">{evidenceError}</p>
            )}
          </div>
        </motion.div>
      )}

      {/* Actions */}
      <div className="mt-10 flex justify-center gap-4">
        <button
          disabled={loading || reloading || legacyChecksLoading}
          onClick={() => {
            onReportClear?.();
            setAssessment(null);
            setLegacyResult(null);
            setJobText('');
            setJobUrl('');
            setIsFinalVerdict(false);
          }}
          className="px-6 py-2 bg-[#e4e9da] border border-[#b9c6b6] text-[#516557] font-mono text-xs uppercase tracking-widest hover:text-black transition-colors"
        >
          Check another posting
        </button>
      </div>
    </div>
  );
}
