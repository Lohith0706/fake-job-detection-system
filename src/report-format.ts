export function riskLabel(verdict: string) {
  switch (verdict) {
    case 'SAFE': return 'Low detected risk';
    case 'SUSPICIOUS': return 'Further checks needed';
    case 'LIKELY_SCAM': case 'HIGH RISK': return 'High detected risk';
    default: return 'Risk unavailable';
  }
}

export function displayTime(timestamp?: string) {
  if (!timestamp || !Number.isFinite(Date.parse(timestamp))) return 'Time unavailable';
  return new Date(timestamp).toISOString().slice(0,19).replace('T',' ') + ' UTC';
}

export function recordValue(value: string | undefined, loading: boolean, error: string) {
  if (loading) return 'Checking…';
  if (error) return 'Check unavailable';
  return value?.trim() || 'N/A';
}
