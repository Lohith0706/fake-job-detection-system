import React, { useState, useRef } from 'react';
import { Shield, AlertTriangle, XCircle, Loader2, ChevronRight, ClipboardCheck } from 'lucide-react';
import { motion } from 'motion/react';
import { API_BASE_URL } from '../config';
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
    `Combined assessment: ${verdict} (${assessment.risk_score}/100).`,
    signalScores.length ? `Individual signal scores: ${signalScores.join('; ')}.` : '',
    findings.length ? `Key findings: ${findings.join('; ')}.` : '',
  ].filter(Boolean).join(' ');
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

export default function JobAnalyzer({
  onAnalysisComplete,
  onReportClear,
}: {
  onAnalysisComplete?: (
    assessment: AssessmentResponse,
    legacyResult: LegacyAnalysisResult | null,
    url: string,
    caseId: string
  ) => void;
  onReportClear?: () => void;
}) {
  const [jobText, setJobText] = useState('');
  const [jobUrl, setJobUrl] = useState('');
  const [companyName, setCompanyName] = useState('');
  const [companyWebsite, setCompanyWebsite] = useState('');
  const [contactEmail, setContactEmail] = useState('');
  const [location, setLocation] = useState('');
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
  const caseIdRef = useRef(`CASE-${Math.floor(1000 + Math.random() * 9000)}-IDENTIFIED`);

  const emitLog = (type: 'info' | 'warn' | 'error' | 'success' | 'debug', message: string) => {
    const bc = new BroadcastChannel('jobguard_logs');
    bc.postMessage({ type, message, timestamp: new Date().toISOString() });
    bc.close();
  };

  const handleAnalyze = async () => {
    if (!jobText.trim()) {
      setError('Paste a job description to assess it. A URL alone is not enough.');
      return;
    }

    setLoading(true);
    onReportClear?.();
    setError('');
    setAssessment(null);
    setLegacyResult(null);
    setLegacyCheckError('');
    setLegacyChecksLoading(true);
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
          company_name: companyName.trim() || undefined,
          company_website: companyWebsite.trim() || undefined,
          contact_email: contactEmail.trim() || undefined,
          location: location.trim() || undefined,
          source_url: jobUrl.trim() || undefined,
        }),
      });
      if (!assessResponse.ok) {
        throw new Error(`Assessment request failed with status ${assessResponse.status}`);
      }

      const assessed = (await assessResponse.json()) as AssessmentResponse;
      caseIdRef.current = `CASE-${Math.floor(1000 + Math.random() * 9000)}-IDENTIFIED`;
      setAssessment(assessed);
      emitLog('success', 'JOB ASSESSMENT COMPLETED.');

      let legacy: LegacyAnalysisResult | null = null;
      try {
        const checksResponse = await fetch(`${API_BASE_URL}/analyze`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            job_text: jobText,
            job_url: jobUrl,
            company_name: companyName.trim() || undefined,
            company_website: companyWebsite.trim() || undefined,
            contact_email: contactEmail.trim() || undefined,
            location: location.trim() || undefined,
          }),
        });
        if (!checksResponse.ok) {
          throw new Error(`Display checks request failed with status ${checksResponse.status}`);
        }
        legacy = (await checksResponse.json()) as LegacyAnalysisResult;
        setLegacyResult(legacy);
      } catch {
        setLegacyCheckError('Display-only checks could not be loaded. The assessment is still available.');
      }

      onAnalysisComplete?.(assessed, legacy, jobUrl, caseIdRef.current);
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
      emitLog('error', 'INSUFFICIENT_DATA: Provide at least one verification input to proceed');
      return;
    }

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
        setLegacyCheckError(data.summary || 'Evidence review is temporarily unavailable.');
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
      onAnalysisComplete?.(finalAssessment, finalResult, jobUrl, caseIdRef.current);
      emitLog('success', 'INVESTIGATION_CLOSED: FINAL_VERDICT_ESTABLISHED.');
      
      // Scroll to top to show final result
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      setLegacyCheckError('Evidence review failed. Please try again.');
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
    const wordCount = jobText.trim() ? jobText.trim().split(/\s+/).length : 0;
    const charCount = jobText.length;

    return (
      <div className="w-full max-w-3xl mx-auto mt-10">
        
        {/* Main Application Header */}
        <div className="mb-6 md:mb-10 text-center animate-in fade-in slide-in-from-top-4 duration-700">
          <h1 className="text-2xl md:text-3xl font-bold uppercase tracking-[0.2em] mb-2 flex items-center justify-center gap-2 md:gap-3 px-2" style={{ color: 'rgba(255, 255, 255, 0.95)' }}>
            <Shield className="w-6 h-6 md:w-8 md:h-8 text-[#ef4444] flex-shrink-0" />
            <span className="truncate">JOB_GUARD_<span className="text-[#ef4444]">CORE</span></span>
          </h1>
          <p className="text-xs tracking-widest uppercase font-mono" style={{ color: 'rgba(255, 255, 255, 0.4)' }}>
            Automated Employment Fraud Detection Matrix
          </p>
        </div>

        {/* Ambient glow behind the glass card */}
        <div className="relative">
          <div
            className="absolute inset-0 -z-10 rounded-[20px]"
            style={{
              background: `radial-gradient(ellipse at 70% 40%, rgba(239, 68, 68, 0.15), transparent 70%),
                           radial-gradient(ellipse at 30% 70%, rgba(200, 40, 40, 0.1), transparent 70%)`,
              filter: 'blur(40px)',
              transform: 'scale(1.15)',
            }}
          />

          {/* Glass card */}
          <div
            className="relative flex-1 flex flex-col p-5 md:p-8 w-full max-w-full"
            style={{
              background: 'rgba(10, 10, 10, 0.6)',
              backdropFilter: 'blur(20px)',
              WebkitBackdropFilter: 'blur(20px)',
              border: '1px solid rgba(255, 255, 255, 0.08)',
              borderRadius: '16px',
            }}
          >
            <div className="mb-6">
              <div className="text-[10px] font-mono tracking-widest uppercase mb-1" style={{ color: 'rgba(239, 68, 68, 0.8)' }}>[ INVESTIGATION ]</div>
              <h2 className="text-2xl font-mono font-bold uppercase tracking-tight mb-1" style={{ color: 'rgba(255, 255, 255, 0.9)' }}>SUBMIT TARGET</h2>
              <p className="text-sm" style={{ color: 'rgba(255, 255, 255, 0.35)' }}>Paste a job description to begin fraud analysis. Add its URL if available.</p>
            </div>

            <div className="space-y-4">
              {/* URL Input — glass-matched */}
              <div
                className="flex items-center px-4 py-3 transition-all"
                style={{
                  background: 'rgba(5, 5, 5, 0.5)',
                  border: '1px solid rgba(255, 255, 255, 0.06)',
                  borderRadius: '12px',
                }}
              >
                <span className="font-mono text-xs md:text-sm mr-2 md:mr-3 whitespace-nowrap" style={{ color: 'rgba(239, 68, 68, 0.7)' }}>URL &gt;</span>
                <input
                  type="url"
                  value={jobUrl}
                  onChange={(e) => setJobUrl(e.target.value)}
                  placeholder="https://company.com/careers/job-post"
                  className="w-full bg-transparent text-xs md:text-sm font-mono outline-none min-w-0"
                  style={{ color: 'rgba(255, 255, 255, 0.85)' }}
                />
              </div>

              <div className="text-center font-mono text-xs" style={{ color: 'rgba(255, 255, 255, 0.15)' }}>── OR ──</div>

              <div className="space-y-2">
                <div className="text-[10px] font-mono tracking-widest uppercase" style={{ color: 'rgba(255, 255, 255, 0.35)' }}>Optional company details</div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {[
                    { value: companyName, setValue: setCompanyName, label: 'Company name', placeholder: 'Company name' },
                    { value: companyWebsite, setValue: setCompanyWebsite, label: 'Company website', placeholder: 'https://company.com' },
                    { value: contactEmail, setValue: setContactEmail, label: 'Contact email', placeholder: 'recruiter@company.com' },
                    { value: location, setValue: setLocation, label: 'Job location', placeholder: 'City, state, pincode' },
                  ].map((field) => (
                    <input
                      key={field.label}
                      type="text"
                      aria-label={field.label}
                      value={field.value}
                      onChange={(event) => field.setValue(event.target.value)}
                      placeholder={field.placeholder}
                      className="w-full bg-[#0a0a0a] border border-[#2a2a2a] focus:border-[#ef4444] px-3 py-2 text-xs font-mono text-[#f5f5f5] outline-none"
                    />
                  ))}
                </div>
              </div>

              {/* Glassmorphism Textarea */}
              <div className="relative">
                <textarea
                  value={jobText}
                  onChange={(e) => setJobText(e.target.value)}
                  placeholder="Start writing something amazing..."
                  className="w-full resize-none text-sm font-mono outline-none"
                  style={{
                    minHeight: '300px',
                    background: 'rgba(5, 5, 5, 0.5)',
                    border: '1px solid rgba(255, 255, 255, 0.06)',
                    borderRadius: '12px',
                    padding: '16px 20px',
                    paddingBottom: '48px',
                    color: 'rgba(255, 255, 255, 0.85)',
                    scrollbarWidth: 'none',
                  }}
                />

                {/* Bottom bar: word/char count + formatting hints */}
                <div
                  className="absolute bottom-0 left-0 right-0 flex items-center justify-between px-5 py-3"
                  style={{
                    borderTop: '1px solid rgba(255, 255, 255, 0.04)',
                    borderRadius: '0 0 12px 12px',
                    background: 'rgba(5, 5, 5, 0.4)',
                  }}
                >
                  <div className="flex items-center gap-2 md:gap-4 font-mono text-[9px] md:text-[10px]" style={{ color: 'rgba(255, 255, 255, 0.25)' }}>
                    <span>{wordCount} words</span>
                    <span className="hidden sm:inline">·</span>
                    <span className="hidden sm:inline">{charCount} chars</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {['B', 'I', 'U'].map((hint) => (
                      <span
                        key={hint}
                        className="flex items-center justify-center text-[10px] font-mono px-2.5 py-1 cursor-default select-none"
                        style={{
                          background: 'rgba(255, 255, 255, 0.04)',
                          border: '1px solid rgba(255, 255, 255, 0.06)',
                          borderRadius: '20px',
                          color: 'rgba(255, 255, 255, 0.2)',
                          fontWeight: hint === 'B' ? 700 : 400,
                          fontStyle: hint === 'I' ? 'italic' : 'normal',
                          textDecoration: hint === 'U' ? 'underline' : 'none',
                        }}
                      >
                        {hint}
                      </span>
                    ))}
                  </div>
                </div>
              </div>

              {error && (
                <div className="p-4 bg-[#ef4444]/15 border border-[#ef4444]/30 rounded-lg text-[#ef4444] text-xs font-mono animate-in fade-in slide-in-from-top-2 duration-300">
                  <div className="flex items-center gap-2 mb-1">
                    <AlertTriangle className="w-3.5 h-3.5" />
                    <span className="font-bold">ASSESSMENT_ERROR</span>
                  </div>
                  {error}
                </div>
              )}

              {/* Analyze Button */}
              <button
                onClick={handleAnalyze}
                disabled={loading}
                className="w-full font-bold py-3.5 font-mono tracking-widest uppercase transition-all"
                style={{
                  background: 'linear-gradient(135deg, rgba(239, 68, 68, 0.7), rgba(180, 30, 30, 0.6))',
                  border: '1px solid rgba(239, 68, 68, 0.2)',
                  borderRadius: '12px',
                  color: 'rgba(255, 255, 255, 0.95)',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'linear-gradient(135deg, rgba(239, 68, 68, 0.85), rgba(200, 40, 40, 0.7))'; }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'linear-gradient(135deg, rgba(239, 68, 68, 0.7), rgba(180, 30, 30, 0.6))'; }}
              >
                {loading ? (
                  <span className="flex items-center justify-center gap-2">
                    <Loader2 className="w-5 h-5 animate-spin" />
                    ASSESSING POSTING...
                  </span>
                ) : '🔒 RUN ANALYSIS'}
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const caseId = caseIdRef.current;
  const timestamp = new Date().toISOString().replace('T', ' ').substring(0, 19) + ' UTC';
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
      />

      {/* NEW: Verification Request System */}
      {assessment.verdict === 'SUSPICIOUS' && !isFinalVerdict && (
        <motion.div 
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="w-full mt-8 bg-[#111111] border border-[#f59e0b] border-l-4 rounded-sm p-8 shadow-[0_0_20px_rgba(245,158,11,0.1)]"
        >
          <div className="flex items-center gap-3 text-[#f59e0b] font-mono font-bold text-lg mb-4">
            <ClipboardCheck className="w-6 h-6" />
            &gt; ADDITIONAL_VERIFICATION_REQUIRED
          </div>
          
          <p className="font-mono text-[#737373] text-sm leading-relaxed mb-8 max-w-3xl">
            Our sensors have flagged this posting as <span className="text-[#f59e0b]">SUSPICIOUS</span>. 
            Confidence is insufficient for a final verdict. 
            Submit additional evidence to complete the investigation.
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
            {getRequestedItems().map((item) => (
              <div key={item.id} className="space-y-2">
                <label className="block text-xs font-mono text-[#f59e0b] uppercase tracking-wider">
                  [ ] {item.label}
                </label>
                <input
                  type="text"
                  value={evidenceInputs[item.id] || ''}
                  onChange={(e) => setEvidenceInputs({...evidenceInputs, [item.id]: e.target.value})}
                  placeholder={item.placeholder}
                  className="w-full bg-[#0a0a0a] border border-[#2a2a2a] focus:border-[#f59e0b] p-3 text-sm font-mono text-[#f5f5f5] outline-none transition-colors"
                />
              </div>
            ))}
          </div>

          <div className="mt-10 flex flex-col items-center">
            <button
              onClick={handleReanalyze}
              disabled={reloading}
              className="w-full md:w-auto px-6 md:px-12 py-4 bg-[#f59e0b] hover:bg-[#d97706] text-[#000] font-bold text-xs md:text-sm font-mono tracking-widest uppercase transition-all disabled:opacity-50"
            >
              {reloading ? (
                <span className="flex items-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin text-black" />
                  REANALYZING_EVIDENCE...
                </span>
              ) : (
                '[ REANALYZE WITH EVIDENCE ]'
              )}
            </button>
            <p className="mt-3 text-[10px] font-mono text-[#737373]">
              FINAL_VERDICT_MODE: INCONCLUSIVE_STATE_REMOVAL_ENABLED
            </p>
            {legacyCheckError && (
              <p className="mt-3 text-xs font-mono text-[#f59e0b]" role="alert">{legacyCheckError}</p>
            )}
          </div>
        </motion.div>
      )}

      {/* Actions */}
      <div className="mt-10 flex justify-center gap-4">
        <button
          onClick={() => {
            onReportClear?.();
            setAssessment(null);
            setLegacyResult(null);
            setJobText('');
            setJobUrl('');
            setCompanyName('');
            setCompanyWebsite('');
            setContactEmail('');
            setLocation('');
            setIsFinalVerdict(false);
          }}
          className="px-6 py-2 bg-[#1a1a1a] border border-[#2a2a2a] text-[#737373] font-mono text-xs uppercase tracking-widest hover:text-white transition-colors"
        >
          &lt; NEW_INVESTIGATION
        </button>
      </div>
    </div>
  );
}
