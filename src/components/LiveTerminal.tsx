import React, { useEffect, useRef } from 'react';
import { Terminal as TerminalIcon, ShieldCheck, Cpu, Database, Globe, Command } from 'lucide-react';

interface LogEntry {
  id: string;
  type: 'info' | 'warn' | 'error' | 'success' | 'debug';
  message: string;
  timestamp: string;
}

interface LiveTerminalProps {
  logs: LogEntry[];
}

export default function LiveTerminal({ logs }: LiveTerminalProps) {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [logs]);


  return <section className="tool-page"><p className="kicker">System activity</p><h1>Terminal</h1>
    <div className="logbook" ref={scrollRef} role="log" aria-label="Integration health and analysis events">
    {logs.map(log=><div className="logline" key={log.id}><time>{new Date(log.timestamp).toLocaleTimeString()}</time><strong data-level={log.type}>{log.type}</strong><span>{log.message}</span></div>)}</div>
    <small>{logs.length} log entries</small></section>;
}
