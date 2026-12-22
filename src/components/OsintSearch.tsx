import React, { useState } from 'react';
import { Search, Loader2 } from 'lucide-react';
import './company-search.css';
import { API_BASE_URL } from '../config';

interface CorporateIntel {
  name: string;
  official_domain: string;
  official_hq: string;
  email_pattern: string;
  is_verified: boolean;
  description: string;
  verification_note?: string;
}

export default function OsintSearch() {
  const [query, setQuery] = useState('');
  const [checkedAt,setCheckedAt] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<CorporateIntel | null>(null);
  const [error, setError] = useState('');

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;

    setLoading(true);
    setError('');
    setResult(null);

    try {
      const response = await fetch(`${API_BASE_URL}/search/intelligence`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query })
      });
      
      const data = await response.json();
      if (data.status === 'error') {
        setError(data.message);
      } else {
        setCheckedAt(new Date().toISOString());
        setResult(data);
      }
    } catch (err) {
      setError('Intelligence server is offline. Please check your backend connection.');
    } finally {
      setLoading(false);
    }
  };


  return <section className="tool-page"><p className="kicker">Employer research</p><h1>Company search</h1>
    <form className="employer-search" onSubmit={handleSearch} role="search" aria-label="Company lookup">
      <label htmlFor="employer">Company name</label>
      <div className="employer-search-field">
        <Search size={20} aria-hidden="true"/>
        <input id="employer" type="search" placeholder="e.g. Tata Motors" value={query} onChange={e=>setQuery(e.target.value)}/>
        <button type="submit" disabled={loading}>
          {loading && <Loader2 size={16} className="animate-spin motion-reduce:animate-none" aria-hidden="true"/>}
          {loading?'Searching…':'Search'}
        </button>
      </div>
    </form>
    {error && <p className="paper" role="alert">{error}</p>}
    {result && <article className="paper"><p className="search-notice">Unverified suggestion</p><h2>{result.name}</h2><p>{result.description}</p>
      <dl>{[['Possible domain',result.official_domain],['Possible headquarters',result.official_hq],['Possible email pattern',result.email_pattern]].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value || 'Unknown'}</dd></div>)}</dl>
      <p>Source: JobGuard AI company search · Retrieved {checkedAt.slice(0,19).replace('T',' ')} UTC</p><p>{result.verification_note}</p><p>These are AI-generated suggestions. Confirm company details through an independent source.</p></article>}
  </section>;
}
