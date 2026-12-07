import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts'
import { TelemetryRecord } from '../types'

const colors: Record<string, string> = { voltage: '#38d6e9', current: '#93e57e', active_power: '#f5b75c', frequency: '#b291ff' }
export default function TelemetryChart({ data, metric, title, unit, color }: { data: TelemetryRecord[]; metric: keyof TelemetryRecord; title: string; unit: string; color?: string }) {
  const chart = [...data].reverse().map((record) => ({ time: new Date(record.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }), value: record[metric] }))
  return <div className="chart-panel"><div className="panel-heading"><div><span className="eyebrow">LIVE TELEMETRY</span><h3>{title}</h3></div><span className="chart-unit">{unit}</span></div><div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={chart}><CartesianGrid stroke="#1e3444" strokeDasharray="3 5" vertical={false} /><XAxis dataKey="time" stroke="#658294" tickLine={false} axisLine={false} minTickGap={32} /><YAxis stroke="#658294" tickLine={false} axisLine={false} width={42} domain={['auto', 'auto']} /><Tooltip contentStyle={{ background: '#0d1d2a', border: '1px solid #244255', borderRadius: 8, color: '#e6f1f6' }} labelStyle={{ color: '#8da8b7' }} formatter={(value) => [`${Number(value).toFixed(2)} ${unit}`, title]} /><Line type="monotone" dataKey="value" stroke={color || colors[String(metric)]} strokeWidth={2.5} dot={false} connectNulls={false} /></LineChart></ResponsiveContainer></div></div>
}
